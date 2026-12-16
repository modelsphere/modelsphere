#!/bin/sh
# Usage: console-crds-check.sh <release namespace>
#
# helm installs a chart's crds/ on the first install and never touches them
# again. Console 0.3.x renders a ReverseProxy (externalSwiss), and its plugins
# render Plugin, ReverseProxy and IAMRole objects; on a cluster upgraded from
# 0.2.x those CRDs are missing, the console upgrade fails on the ReverseProxy,
# and the plugins' objects are skipped without a word, so the pages never
# appear. Refuse the upgrade until the CRDs have been applied by hand.
#
# A first install is let through: helm installs crds/ itself then.
set -eu
ns=$1

if [ -z "$(kubectl -n "$ns" get secret -l owner=helm,name=console --ignore-not-found -o name)" ]; then
  echo "console: no release in $ns yet; helm installs its CRDs with it"
  exit 0
fi
missing=""
for crd in reverseproxies.iam.theriseunion.io roletemplates.iam.theriseunion.io plugins.modelsphere.dev; do
  if [ -z "$(kubectl get crd "$crd" --ignore-not-found -o name)" ]; then
    missing="$missing $crd"
  fi
done
if [ -n "$missing" ]; then
  echo "console: these CRDs are missing (helm upgrade does not install crds/):$missing" >&2
  echo "Apply the CRDs of the console chart being installed first, e.g." >&2
  echo "  d=\$(mktemp -d) && helm pull modelsphere/console --version <version> --untar --untardir \"\$d\" && kubectl apply --server-side -f \"\$d/console/crds/\"" >&2
  exit 1
fi
echo "console: CRDs present"
