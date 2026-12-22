# 30. Argo CD projects bound what a commit can deploy, and failed syncs retry themselves

- **Status:** Accepted. Extends ADR 0016 (Argo CD GitOps architecture) and
  ADR 0020 (bootstrap and policy-first ordering).

## Context

**Every Application was in Argo CD's built-in `default` project.** That
project allows any source repository, any destination namespace and any
resource kind. The app-of-apps syncs `deploy/argocd/apps/` from `main`,
so a single commit there could add an Application that deploys anything,
anywhere: into `kube-system`, into `argocd` itself (its RBAC ConfigMap
included), or from a different repository entirely. The GitOps boundary
was "whoever can push to `main`", with nothing narrower behind it.

**A failed sync stayed failed.** The close-out audit's baseline run hit
it. vLLM crash-looped at startup for a host-side reason (the Windows
commit limit, recorded in the RUNBOOK), and the `palisade` app's sync
used up Argo CD's default retries while it did. Argo CD does not
re-attempt a failed automated sync of the same commit, so the gateway
(sync-wave 2, waiting on vLLM) was never created. It stayed that way
after vLLM recovered by itself, until someone synced by hand. For a
platform whose claim is "no human in the loop", that is the wrong
failure mode.

## Decision

**Three projects, in `deploy/argocd/projects.yaml`:**

| Project | Used by | Sources | Destinations | Cluster-scoped kinds |
| --- | --- | --- | --- | --- |
| `default` | nothing | none | none | none |
| `palisade-bootstrap` | the root app-of-apps | this repository | `argocd` only, and only `Application` objects | none |
| `palisade` | the five workload apps | this repository | `palisade`, `monitoring` | `Namespace`, `ClusterPolicy`, `ClusterRole`, `ClusterRoleBinding` |

The kinds were listed from the rendered manifests, not guessed: the two
Namespaces, the three Kyverno ClusterPolicies, and kube-state-metrics'
read-only role and binding.

`default` is emptied rather than left alone. Otherwise a commit could
simply change `project: palisade` to `project: default` and get
everything back.

**The projects file is applied by `make gitops`, not synced by Argo CD.**
If the root app managed its own boundary, a commit could widen the
boundary in the same change that used it. Changing a project takes
someone with cluster access re-running the bootstrap. That is the same
trust step that installs Argo CD in the first place.

**Every child app retries without limit, with backoff capped at 5
minutes** (`retry.limit: -1`, starting at 15 s, doubling). A transient
failure now heals by itself once its cause clears, and a permanent one
keeps showing as a failing sync in Argo CD and in Prometheus, the same
as before.

## Verification

- `kubeconform -strict` validates all three AppProjects and the retry
  blocks against Argo CD's published CRD schema (the `manifests`
  workflow, ADR 0029).
- `tests/argocd/check_projects.py` checks every Application against
  its project in the same workflow (see below for why that was needed).
- The clean rebuild ran the new bootstrap end to end. All Applications
  reached Synced and Healthy under the new projects.
- Three test Applications were refused live with `InvalidSpecError`: one
  in `palisade` aimed at `kube-system` ("do not match any of the allowed
  destinations in project 'palisade'"), one with a foreign source repo,
  and one in the locked `default` project. Recorded in
  `docs/evidence/m5/12-close-out-appproject-refusal.txt`.

## What went wrong rolling it out

The first push of this change took the live app-of-apps down. The root
Application had no `destination.namespace`: Argo CD had always filled it
in from each child manifest's own `metadata.namespace`. But a project's
destination check reads the field *as written*, so `''` did not match
`palisade-bootstrap`'s single permitted namespace, `argocd`. Root stopped
syncing, which left the five children in the now-locked `default`
project. Running workloads were untouched, since Argo CD deletes nothing
it can't sync, but nothing could deploy until `namespace: argocd` was
added and root re-applied.

kubeconform passed the broken manifest, because each object was valid on
its own. `tests/argocd/check_projects.py` now runs in the `manifests`
workflow. It checks every Application's source and destination against
the project it names, and refuses the `default` project. It fails on the
root manifest exactly as it was first pushed, on an app moved to
`default`, and on an app aimed at `kube-system`.

## Rejected

- **One project for everything, root included.** The root app would then
  need `argocd` as a destination, which would let every workload app
  write there too.
- **Let the root app sync the projects file.** Rejected for the reason
  above: the boundary has to sit outside what it constrains.
- **A finite but larger retry limit.** It only moves the cliff. A capped
  backoff costs one sync attempt every 5 minutes while something is
  broken, and a broken thing is meant to be noticed anyway.

## Limitations

- `ClusterRoleBinding` is an allowed kind, so a commit can still bind a
  powerful role to a service account in `palisade` or `monitoring`. The
  project bounds *where* and *what kind*, not *how much privilege*.
  Branch protection on `main` (no force-push, no deletion) and pull
  requests are what guard that, and in a team setting so would required
  review.
- The projects stop Argo CD from deploying out of bounds. They do not
  stop a person with `kubectl` access, which is the same as before.
