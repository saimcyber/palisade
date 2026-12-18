"""Checks every Argo CD Application against the AppProject it names.

kubeconform validates each object on its own; it cannot see that an
Application's source or destination is outside its project, which Argo CD
only reports once the app is live (and then refuses to sync it). That is
exactly how the root app was first shipped with an empty destination
namespace (ADR 0030). This runs in the manifests workflow.

Usage: check_projects.py <projects.yaml> <application.yaml>...
"""

import fnmatch
import sys

import yaml


def load(path):
    with open(path, encoding="utf-8") as f:
        return [d for d in yaml.safe_load_all(f) if d]


def permitted(value, patterns):
    return any(fnmatch.fnmatchcase(value, p) for p in patterns)


def main(argv):
    projects = {
        p["metadata"]["name"]: p["spec"]
        for p in load(argv[1])
        if p["kind"] == "AppProject"
    }
    errors = []
    apps = [
        d for path in argv[2:] for d in load(path) if d.get("kind") == "Application"
    ]
    for app in apps:
        name, spec = app["metadata"]["name"], app["spec"]
        proj_name = spec.get("project", "default")
        proj = projects.get(proj_name)
        if proj is None:
            errors.append(f"{name}: project {proj_name!r} is not defined in {argv[1]}")
            continue
        if proj_name == "default":
            errors.append(f"{name}: uses the locked 'default' project")
        repo = spec["source"]["repoURL"]
        if not permitted(repo, proj.get("sourceRepos") or []):
            errors.append(f"{name}: source {repo} not permitted by project {proj_name}")
        dest = spec.get("destination", {})
        server, ns = dest.get("server", ""), dest.get("namespace", "")
        ok = any(
            permitted(server, [d.get("server", "")])
            and permitted(ns, [d.get("namespace", "")])
            for d in proj.get("destinations") or []
        )
        if not ok:
            errors.append(
                f"{name}: destination server={server!r} namespace={ns!r} not permitted by project {proj_name}"
            )
    for e in errors:
        print("FAIL", e)
    print(
        f"{len(apps)} Applications checked against {len(projects)} projects: {len(errors)} problem(s)"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
