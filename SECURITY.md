# Security policy

## Reporting a vulnerability

Please do not put exploit details in a public issue. Open an issue that only
says you have a security report, and I will arrange a private channel with you.

Useful things to include once we are talking: the file or component, what an
attacker gains, and the steps to reproduce it.

## Supported version

Only the current `main` branch is maintained. This is a solo project that runs
on a single machine and has no production users, so there is no backport policy
and no guaranteed response time.

## What is already known

[`docs/THREAT-MODEL.md`](docs/THREAT-MODEL.md) maps each threat to its control
and lists the gaps that are accepted on purpose. [`docs/FUTURE.md`](docs/FUTURE.md)
lists what would close them. A report that one of the listed controls does not
hold is exactly the kind worth sending.

## Verifying an image

Every published image is signed by this repository's own GitHub Actions
workflow, with no stored key:

```bash
cosign verify ghcr.io/saimcyber/palisade-gateway:latest \
  --certificate-identity https://github.com/saimcyber/palisade/.github/workflows/ci.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```
