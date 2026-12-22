#!/usr/bin/env bash
# Tests `make preflight` and `make init-db` against a fake kubectl; no cluster needed.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/kubectl" <<'K'
#!/usr/bin/env bash
echo "$*" >> "$LOG"
case "$*" in
  *"get clusters.postgresql.cnpg.io cnpg --ignore-not-found"*)
    case "$CASE" in
      exists) echo cluster.postgresql.cnpg.io/cnpg ;;
      apierror) echo "connection refused" >&2; exit 1 ;;
    esac ;;
  # app-secret creates the Secret only when this lookup fails. If it ever decides
  # some other way, the write count of the `fresh` case below has to be re-derived.
  *"get secret"*) exit 1 ;;
  "get crd"*) [ "$CASE" != nocrd ] ;;
  "get storageclass"*) [ "$CASE" != nosc ] ;;
  "apply -f -") cat >/dev/null ;;
  "apply"*"./pooler/"*) [ "$CASE" != poolerfail ] ;;
esac
K
chmod +x "$tmp/kubectl"
fail=0
# check <case> <target> <expected ok|err> <expected number of writes>
check() {
  export CASE=$1 LOG=$tmp/log; : > "$LOG"
  if PATH="$tmp:$PATH" make "$2" >"$tmp/out" 2>&1; then rc=ok; else rc=err; fi
  writes=$(awk '/(^| )(apply|create|delete|patch) / && !/dry-run/ {n++} END{print n+0}' "$LOG")
  if [ "$rc" = "$3" ] && [ "$writes" = "$4" ]; then echo "ok   $1 $2"
  else echo "FAIL $1 $2: got $rc/$writes, want $3/$4"; cat "$tmp/out" "$LOG"; fail=1; fi
}
check fresh      init-db   ok  4   # namespace, secret, cluster, pooler
check exists     init-db   ok  0
check apierror   init-db   err 0
check poolerfail init-db   err 4
check fresh      preflight ok  0
check nocrd      preflight err 0
check nosc       preflight err 0
exit $fail
