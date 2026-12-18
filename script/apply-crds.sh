#!/bin/sh
# Usage: apply-crds.sh <chart ref> [version]
#
# Apply a chart's crds/ before helm is asked to upgrade it.
#
# helm installs a chart's crds/ on the FIRST install and never again. Console
# 0.3.x renders a ReverseProxy, and its plugins render Plugin, ReverseProxy and
# IAMRole objects, so on a cluster upgraded from 0.2.x those kinds do not exist
# yet. console-crds-check.sh refuses such an upgrade -- but it is a presync hook,
# and `helmfile apply` renders and diffs every release before it runs any hook,
# so the run dies on the console's render first and the hook never speaks. This
# runs as its own step, ahead of all that.
#
# The chart ref is whatever helmfile resolved: a local .tgz under chartsDir in an
# offline install, or repo/name for an online one.
set -eu
ref=$1
ver=${2:-}

d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
case "$ref" in
  *.tgz) tar xzf "$ref" -C "$d" ;;
  *)     helm pull "$ref" ${ver:+--version "$ver"} --untar --untardir "$d" >/dev/null ;;
esac

crds=$(find "$d" -mindepth 2 -maxdepth 3 -type d -name crds | head -1)
if [ -z "$crds" ] || [ -z "$(ls -A "$crds" 2>/dev/null)" ]; then
  echo "apply-crds: $ref carries no crds/, nothing to do"
  exit 0
fi
# Server-side: these are applied again on every run, and a CRD that another
# tool also manages must not be fought over with the last-applied annotation.
kubectl apply --server-side --force-conflicts -f "$crds"
