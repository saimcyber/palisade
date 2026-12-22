# 31. Sign only what was scanned; pin every binary and image by content

- **Status:** Accepted. Extends ADR 0008 (keyless signing), ADR 0010
  (Trivy gate) and ADR 0018 (Sigstore bundle verification).

## Context

The supply-chain claim is that every image in production passed a
vulnerability gate before it was signed, and that admission only runs
signed images. The close-out audit found that the first half did not
quite hold, and that several things the chain depends on were pinned
only by name.

| # | Finding |
| --- | --- |
| 1 | All four image workflows built the image twice: once with `load: true` to scan locally, then again with `push: true`. The digest that was signed and deployed came from the second build, which Trivy never saw. The build cache makes the two usually identical, but nothing checked that. The pushed digest also covers attestation manifests the local image never had. |
| 2 | The `cosign` binary inside the model-verify image, which is the tool that checks the model manifest's signature, was downloaded with `curl` and no checksum. So was `sops` in the Argo CD plugin sidecar, which decrypts every Secret. So was `syft` in CI, which writes the SBOM that gets attested. |
| 3 | vLLM, Redis, Grafana, Prometheus and kube-state-metrics were pinned by tag only. A tag can be re-pointed upstream, and the node would then run the new image with nothing in git changing. |
| 4 | `main` had no protection, so force-pushes and branch deletion were allowed. A force-pushed history rewrite during M5 re-ran every workflow, including `terraform` against an AWS account that no longer existed, which is why it was red (ADR 0028). Dependabot alerts were off, and no `dependabot.yml` moved the pins. |

## Decision

**Scan the pushed digest, then sign.** Each image workflow keeps the
pre-push gate, so nothing that fails reaches the registry. It then runs
Trivy a second time against `image@<pushed digest>`, with the same
severity threshold and the same `.trivyignore`. `cosign sign` and
`cosign attest` run only if that second scan passes. If it fails, the
image exists in the registry but is unsigned, and Kyverno refuses it at
admission (ADR 0018). That is the intended failure mode.

**Checksum every downloaded binary.** The cosign, sops and syft downloads
are checked with `sha256sum -c` against the values the projects publish
(`cosign_checksums.txt`, `sops-*.checksums.txt`, `syft_*_checksums.txt`).
Both Dockerfiles were rebuilt locally to prove the checks pass. The new
`manifests` workflow (ADR 0029) does the same for helm, kubeconform and
the Kyverno CLI.

**Pin third-party images as `tag@sha256:<index digest>`.** The tag stays
for people and the digest is what the node pulls. Each digest is the
multi-arch index digest, read twice from the registry with `docker buildx
imagetools inspect` to confirm it was stable, so anyone can reproduce it.
The chart takes an optional `image.digest` for Redis and vLLM. The plain
observability manifests carry it inline.

That change surfaced a real interaction. `make gitops` pre-pulls the
8 GiB vLLM image into the node with `ctr` (docs/CONVENTIONS.md explains why). An
image pulled by tag is recorded by containerd under that tag only, and
the CRI then cannot resolve the pod's `repo:tag@digest` reference
against it: `crictl inspecti` returned not-found for both forms. The
first start would have pulled again. The pre-pull now uses the digest
from `values.yaml`, after which both reference forms resolve.

**Protect `main` and let Dependabot move the pins.** A repository ruleset
on `main` blocks force-pushes and deletion. Ordinary pushes still work,
since this is a one-person project with no second reviewer to require.
Dependabot alerts and security updates are on, and `.github/dependabot.yml`
opens grouped weekly PRs for the pinned GitHub Actions, the pip
requirements, the Dockerfile base images and the Terraform providers.
Every one of those PRs goes through the same CI gates as any other
change.

## Rejected

- **Build once and push the scanned image** (`load` then `docker push`
  of the same local image). The scanned and pushed bytes would match, but
  a plain push drops the provenance attestation buildx adds today.
  Re-scanning the digest proves the same property with no change to how
  images are built.
- **Verify Trivy's own attestation at admission** (scan result as a
  signed in-toto predicate, checked by Kyverno). That is stronger: the
  cluster itself would require a recent passing scan. It needs a second
  attestation type and policy and is listed in `docs/FUTURE.md`.
- **Mirror third-party images into GHCR and sign them ourselves.** That
  would bring vLLM under the signature policy, but our signature would
  only assert that we copied the image, not that it is trustworthy. A
  digest pin states exactly what is trusted, without implying more.

## Limitations

- A digest pin stops silent change. It does not make an upstream image
  trustworthy. vLLM's image is still trusted on its publisher's word
  (THREAT-MODEL.md), now at one exact build.
- Checksums from the same release page as the binary protect against a
  corrupted or swapped download, not against a compromised release
  process. Verifying the publishers' own signatures on those checksum
  files would close that, and is not done here.
