#!/bin/sh
# Usage: higress-idle-timeout.sh <namespace> <seconds>
#
# higress-core renders its ConfigMap higress-config by merging the live copy
# over the chart values, and the live copy wins (lookup + merge in the chart's
# templates/configmap.yaml). A changed downstream.idleTimeout therefore never
# reaches a cluster that already has the ConfigMap: one from an earlier
# install, or one the console wrote. When the live value differs, delete the
# ConfigMap so the upgrade right after this hook renders it from values again.
# Running pods keep their mounted copy for the seconds in between.
set -eu
ns=$1
want=$2

if [ -z "$(kubectl -n "$ns" get configmap higress-config --ignore-not-found -o name)" ]; then
  echo "higress-config not there yet: nothing to do (the install renders it from values)"
  exit 0
fi
data=$(kubectl -n "$ns" get configmap higress-config -o jsonpath='{.data.higress}')
# The chart writes block style with two-space indent. Anything else (flow style,
# other indentation, no downstream.idleTimeout at all) parses as empty, and an
# empty value is treated as wrong rather than as "nothing to do": the merge
# would keep whatever that copy holds.
cur=$(printf '%s\n' "$data" | awk '
  /^[^ ]/ { ds = ($0 ~ /^downstream:/); next }
  ds && /^  idleTimeout:/ { sub(/^  idleTimeout:[ ]*/, ""); gsub(/["'\'']/, ""); print; exit }')

if [ "$cur" = "$want" ]; then
  echo "higress-config downstream.idleTimeout: $cur, want $want: nothing to do"
  exit 0
fi
echo "higress-config downstream.idleTimeout is ${cur:-unreadable}, want $want: deleting the ConfigMap so the chart renders it again"
kubectl -n "$ns" delete configmap higress-config
