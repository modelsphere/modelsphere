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

data=$(kubectl -n "$ns" get configmap higress-config --ignore-not-found \
  -o jsonpath='{.data.higress}')
cur=$(printf '%s\n' "$data" | awk '
  /^[^ ]/ { ds = ($0 ~ /^downstream:/); next }
  ds && /^  idleTimeout:/ { sub(/^  idleTimeout:[ ]*/, ""); gsub(/["'\'']/, ""); print; exit }')

if [ -z "$cur" ] || [ "$cur" = "$want" ]; then
  echo "higress-config downstream.idleTimeout: ${cur:-unset}, want $want: nothing to do"
  exit 0
fi
echo "higress-config downstream.idleTimeout is $cur, want $want: deleting the ConfigMap so the chart renders it again"
kubectl -n "$ns" delete configmap higress-config
