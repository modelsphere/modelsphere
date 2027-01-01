#!/usr/bin/env bash
#
# test_cilium_cluster_name.sh — cilium-cluster-name-check.sh with a fake
# kubectl, and the helmfile render of its presync hook. No cluster.
#
# Usage: bash script/test_cilium_cluster_name.sh
#
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
SUT="$ROOT/cni/cilium-cluster-name-check.sh"
PASS=0; FAIL=0
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
NS=cilium-ns
WANT=mesh-a
LIVE=mesh-b

ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad()  { FAIL=$((FAIL+1)); printf '  FAIL %s\n     want: %s\n     got:  %s\n' "$1" "$2" "$3"; }
check(){ [ "$2" = "$3" ] && ok "$1" || bad "$1" "$2" "$3"; }

cat > "$TMP/kubectl" << 'EOF'
#!/bin/sh
[ "$2" = "$EXPECT_NS" ] || { echo "namespace: $2" >&2; exit 1; }
[ "$MODE" = error ] && { echo "connection refused" >&2; exit 1; }
case "$4" in
  configmap)
    [ "$MODE" = missing ] && exit 0
    case "$*" in
      *jsonpath*) printf '%s\n' "$LIVE" ;;
      *) printf 'configmap/%s\n' "$5" ;;
    esac
    ;;
  secret)
    case "$MODE" in
      rename) ;;
      partial) [ "$5" = hubble-relay-client-certs ] && exit 0; printf 'secret/%s\n' "$5" ;;
      *) printf 'secret/%s\n' "$5" ;;
    esac
    ;;
  *) echo "kind: $4" >&2; exit 1 ;;
esac
EOF
chmod +x "$TMP/kubectl"

# run <mode>
run() {
  OUT=$(PATH="$TMP:$PATH" EXPECT_NS="$NS" MODE="$1" LIVE="$LIVE" sh "$SUT" "$NS" "$WANT" 2>"$TMP/err")
  RC=$?
  ERR=$(cat "$TMP/err")
}

echo "1. fresh cluster"
run missing
check "exit" 0 "$RC"

echo "2. matching name"
LIVE=$WANT run match
check "exit" 0 "$RC"

echo "3. mismatch"
run mismatch
check "exit" 1 "$RC"
case "$ERR" in
  *"$WANT"* ) ok "configured name" ;;
  *) bad "configured name" "$WANT" "$ERR" ;;
esac
case "$ERR" in
  *"$LIVE"* ) ok "live name" ;;
  *) bad "live name" "$LIVE" "$ERR" ;;
esac

echo "4. kubectl failure"
run error
check "exit" 1 "$RC"

echo "5. rename, both secrets gone"
run rename
check "exit" 0 "$RC"

echo "6. one secret still present"
run partial
check "exit" 1 "$RC"

echo "7. helmfile render"
if ! command -v helmfile >/dev/null 2>&1; then
  bad "helmfile" "on PATH" "missing"
else
  build() {
    helmfile --skip-deps -f "$ROOT/helmfile.yaml.gotmpl" -e default -l name=cilium build "$@" >"$TMP/out" 2>"$TMP/herr"
    RC=$?
  }
  build
  check "disabled build" 0 "$RC"
  if grep -q cilium-cluster-name-check.sh "$TMP/out"; then
    bad "disabled: no hook" "absent" "present"
  else
    ok "disabled: no hook"
  fi

  build --state-values-set enabled.cilium=true --state-values-set cilium.gatewayAPI=false \
    --state-values-set namespaces.cilium=cilium-ns --state-values-set cilium.clusterName=mesh-a
  check "enabled build" 0 "$RC"
  hook=$(grep -A6 cilium-cluster-name-check.sh "$TMP/out" || true)
  case "$hook" in
    *cilium-ns*) ok "namespace arg" ;;
    *) bad "namespace arg" "cilium-ns" "$hook" ;;
  esac
  case "$hook" in
    *mesh-a*) ok "cluster name arg" ;;
    *) bad "cluster name arg" "mesh-a" "$hook" ;;
  esac
  if grep -q gateways.gateway.networking.k8s.io "$TMP/out"; then
    bad "gatewayAPI off" "no gateway hook" "present"
  else
    ok "gatewayAPI off"
  fi

  build --state-values-set enabled.cilium=true --state-values-set cilium.gatewayAPI=true
  check "gateway build" 0 "$RC"
  if grep -q cilium-cluster-name-check.sh "$TMP/out" && grep -q gateways.gateway.networking.k8s.io "$TMP/out"; then
    ok "gatewayAPI on: both hooks"
  else
    bad "gatewayAPI on: both hooks" "both" "$(grep -E 'cilium-cluster-name-check|gateways.gateway' "$TMP/out" || true)"
  fi
fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
