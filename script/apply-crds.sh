#!/bin/sh
# Usage: apply-crds.sh <chart ref> [version]
#
# Apply the CustomResourceDefinitions a chart carries, before helm is asked to
# upgrade it and before any controller watches them.
#
# helm installs a chart's crds/ on the FIRST install and never again, so a chart
# that gained a CRD between two versions breaks on upgrade -- see the helm-crds
# target in the Makefile for the three shapes that failure takes.
#
# The chart ref is whatever helmfile resolved: a local .tgz under chartsDir in an
# offline install, or repo/name (or an oci:// ref) for an online one.
set -eu
ref=$1
ver=${2:-}

d=$(mktemp -d)
clean() { rm -rf "$d"; }
trap clean EXIT

# Exit 2, distinct from a failure to apply, when the chart cannot be read: the
# caller treats that as a warning, since a chart it cannot fetch is usually one
# it cannot install either, and most carry no CRDs at all.
case "$ref" in
  *.tgz) tar xzf "$ref" -C "$d" || exit 2 ;;
  *)     helm pull "$ref" ${ver:+--version "$ver"} --untar --untardir "$d" >/dev/null || exit 2 ;;
esac

# Every directory named crds, at any depth: a subchart can carry its own, and
# kube-prometheus-stack's CRDs live in a SUBCHART named "crds", whose own
# Chart.yaml and values.yaml sit in a directory of that name and are not CRDs.
# Hence the kind check per file rather than applying a directory wholesale.
found=0
for c in $(find "$d" -type d -name crds | sort); do
  for f in "$c"/*.yaml "$c"/*.yml; do
    [ -f "$f" ] || continue
    grep -q '^kind: CustomResourceDefinition' "$f" || continue
    # Server-side: these are applied on every bootstrap, and the big ones
    # (prometheus) do not fit in the last-applied annotation at all.
    kubectl apply --server-side --force-conflicts -f "$f"
    found=$((found + 1))
  done
done

[ "$found" -gt 0 ] || echo "apply-crds: $ref carries no CRDs, nothing to do"
