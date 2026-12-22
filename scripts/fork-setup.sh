#!/usr/bin/env bash
# =============================================================================
#  Palisade - make a fork deployable: your repo URL, your age key, your secrets
#
#  WHY THIS EXISTS
#  ----------------
#  Two things in this repository only work for its original owner. Argo CD
#  syncs from the original GitHub URL, and both Secrets are encrypted to an
#  age key that was never committed (docs/adr/0015). This replaces both.
#
#  The published images need no change: they are public, and the Kyverno
#  policy checks them against the identity that really signed them. Build
#  your own and that identity, in deploy/policies/kyverno-verify-signatures.yaml,
#  has to become yours.
#
#  It refuses to run on a checkout whose secrets your key already decrypts,
#  and never overwrites an existing age key or tenant key.
#
#  Usage: scripts/fork-setup.sh https://github.com/<you>/palisade.git
# =============================================================================
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

NEW_URL="${1:-}"
OLD_URL="https://github.com/saimcyber/palisade.git"
CONF="${PALISADE_CONFIG_DIR:-$HOME/.config/palisade}"
KEY_FILE="$CONF/age.key"
GATEWAY_SECRET=deploy/secrets/gateway-secret.enc.yaml
GRAFANA_SECRET=deploy/observability-secrets/grafana-secret.enc.yaml

ok()  { printf '  \033[32mok\033[0m   %s\n' "$*"; }
die() { printf '  \033[31mfail\033[0m %s\n' "$*" >&2; exit 1; }

[[ "$NEW_URL" =~ ^https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\.git$ ]] \
  || die "usage: $0 https://github.com/<you>/<repo>.git"
[ "$NEW_URL" != "$OLD_URL" ] || die "that is the original repository, not a fork"
for tool in age-keygen sops openssl sha256sum; do
  command -v "$tool" >/dev/null || die "$tool not found - run 'make tools' first"
done

export SOPS_AGE_KEY_FILE="$KEY_FILE"
if [ -f "$KEY_FILE" ] && sops decrypt "$GATEWAY_SECRET" >/dev/null 2>&1; then
  die "your key already decrypts $GATEWAY_SECRET - nothing to set up"
fi

umask 077
mkdir -p "$CONF"
[ -f "$KEY_FILE" ] || age-keygen -o "$KEY_FILE" 2>/dev/null
RECIPIENT="$(age-keygen -y "$KEY_FILE")"
sed -i -E "s/^( *age: ).*/\1$RECIPIENT/" .sops.yaml
ok "age key at $KEY_FILE, recipient set in .sops.yaml"

# tenant-a, tenant-b, tenant-public. The raw keys stay in $CONF.
hashes=()
for t in a b c; do
  f="$CONF/demo-tenant-$t-key"
  [ -s "$f" ] || openssl rand -hex 32 > "$f"
  hashes+=("$(tr -d '\n' < "$f" | sha256sum | cut -d' ' -f1)")
done
ok "tenant API keys in $CONF/demo-tenant-{a,b,c}-key"

# Written beside the target and moved, so a failed encrypt leaves the old file.
encrypt_to() {
  sops encrypt --filename-override "$1" /dev/stdin > "$1.new" || { rm -f "$1.new"; die "could not encrypt $1"; }
  chmod 644 "$1.new"
  mv "$1.new" "$1"
}

encrypt_to "$GATEWAY_SECRET" <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: palisade-gateway-secret
  namespace: palisade
type: Opaque
stringData:
  TENANTS: '{"${hashes[0]}":{"name":"tenant-a","rate_limit_per_minute":120,"token_budget":50000},"${hashes[1]}":{"name":"tenant-b","rate_limit_per_minute":120,"token_budget":500},"${hashes[2]}":{"name":"tenant-public","rate_limit_per_minute":10,"token_budget":3000}}'
YAML
encrypt_to "$GRAFANA_SECRET" <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: grafana-admin
  namespace: monitoring
type: Opaque
stringData:
  GF_SECURITY_ADMIN_PASSWORD: "$(openssl rand -hex 24)"
YAML
ok "both Secrets regenerated and encrypted to your key"

grep -rl --include='*.yaml' "$OLD_URL" deploy/argocd | xargs -r sed -i "s#$OLD_URL#$NEW_URL#"
ok "Argo CD applications and projects point at $NEW_URL"

cat <<MSG

Back up $KEY_FILE: without it, neither Secret can be read again.
Next: review 'git diff', commit, push to main, then run 'make gitops'.
MSG
