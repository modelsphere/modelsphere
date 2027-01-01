#!/bin/sh
# Usage: cilium-cluster-name-check.sh <namespace> <cluster name>
#
# Hubble's server certificate is valid for *.<cluster>.hubble-grpc.cilium.io,
# and the chart keeps hubble-server-certs and hubble-relay-client-certs on
# upgrade. A different name leaves hubble-relay crash-looping. A missing
# ConfigMap is a first install. A mismatch is allowed only when both secrets
# are already gone, so this upgrade can mint new certificates.
set -eu
ns=$1
want=$2

name=$(kubectl -n "$ns" get configmap cilium-config --ignore-not-found -o name)
if [ -z "$name" ]; then
  echo "cilium: no cilium-config in $ns yet"
  exit 0
fi
live=$(kubectl -n "$ns" get configmap cilium-config -o jsonpath='{.data.cluster-name}')
if [ "$live" = "$want" ]; then
  echo "cilium: cluster-name $live"
  exit 0
fi

left=""
for s in hubble-server-certs hubble-relay-client-certs; do
  got=$(kubectl -n "$ns" get secret "$s" --ignore-not-found -o name)
  if [ -n "$got" ]; then
    left="$left $s"
  fi
done
if [ -z "$left" ]; then
  echo "cilium: cluster-name $live -> $want, and both Hubble TLS secrets are gone"
  exit 0
fi

echo "cilium: cilium-config cluster-name is $live, cilium.clusterName is $want" >&2
echo "Hubble TLS certificates keep SANs for the old name (*.$live.hubble-grpc.cilium.io). The chart reuses hubble-server-certs and hubble-relay-client-certs, so hubble-relay crash-loops." >&2
echo "Set cilium.clusterName to $live, or delete both secrets and rerun:" >&2
echo "  kubectl -n $ns delete secret hubble-server-certs hubble-relay-client-certs" >&2
exit 1
