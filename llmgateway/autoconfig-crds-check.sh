#!/bin/sh
# Usage: autoconfig-crds-check.sh <release namespace>
#
# helm installs a chart's crds/ on the first install and never touches them
# again, so an upgraded autoconfig would start against the CRDs of the release
# it replaced. From 0.5.2 the controllers need APIConsumer.spec.models: without
# it the APIConsumer and ModelFleet controllers do not run, key-auth never gets
# its consumer list, and the Higress gateway rejects every request. Refuse the
# upgrade until the CRDs have been applied by hand.
#
# A first install is let through: helm installs crds/ itself then.
set -eu
ns=$1

if [ -z "$(kubectl -n "$ns" get secret -l owner=helm,name=autoconfig --ignore-not-found -o name)" ]; then
  echo "autoconfig: no release in $ns yet; helm installs its CRDs with it"
  exit 0
fi
missing=""
for crd in modelfleets.routing.modelsphere.dev apiconsumers.routing.modelsphere.dev; do
  if [ -z "$(kubectl get crd "$crd" --ignore-not-found -o name)" ]; then
    missing="$missing $crd"
  fi
done
if [ -z "$missing" ]; then
  t=$(kubectl get crd apiconsumers.routing.modelsphere.dev \
    -o jsonpath='{.spec.versions[*].schema.openAPIV3Schema.properties.spec.properties.models.type}')
  [ -n "$t" ] || missing=" apiconsumers.routing.modelsphere.dev (no spec.models)"
fi
if [ -n "$missing" ]; then
  echo "autoconfig: these CRDs are missing or older than this release:$missing" >&2
  echo "Apply the CRDs of the autoconfig chart being installed first (helm upgrade does not update crds/), e.g." >&2
  echo "  helm pull modelsphere/autoconfig --version <version> --untar && kubectl apply --server-side -f autoconfig/crds/" >&2
  exit 1
fi
echo "autoconfig: CRDs present, APIConsumer has spec.models"
