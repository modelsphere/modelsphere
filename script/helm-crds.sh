#!/bin/sh
# Usage: helm-crds.sh <helmfile args...>
#
# Apply the CustomResourceDefinitions carried by every installed release's
# chart. See the helm-crds target in the Makefile for why this exists.
#
# CRD_RELEASES in the environment narrows it to charts matching those words.
set -eu

# `helm pull repo/chart` resolves the alias against the user's helm
# configuration, and nothing up to this point registers one: `helmfile list`
# does not, and helmfile only adds the repositories when it applies -- which is
# after this. Without this line the first run on a new machine reports
# "repo modelsphere not found" for every chart.
helmfile "$@" repos >/dev/null

# No `2>/dev/null` and no unchecked pipeline: a failure to enumerate has to be
# loud. The first version of this swallowed helmfile's stderr and let a broken
# environment through as "nothing to do", which is the very shape of failure
# this target exists to remove.
if ! json=$(helmfile "$@" list --output json); then
  echo "helm-crds: could not list releases (see helmfile's error above)" >&2
  exit 1
fi

charts=$(mktemp)
status=$(mktemp)
clean() { rm -f "$charts" "$status"; }
trap clean EXIT

if ! printf '%s' "$json" | python3 -c '
import json, sys
for r in json.load(sys.stdin):
    if r.get("installed"):
        print(r["chart"], r["version"])
' | sort -u > "$charts"; then
  echo "helm-crds: could not read the release list helmfile printed" >&2
  exit 1
fi

if [ ! -s "$charts" ]; then
  echo "helm-crds: this environment has no installed releases -- wrong ENV?" >&2
  exit 1
fi

: > "$status"
while read -r ref ver; do
  [ -n "$ref" ] || continue
  if [ -n "${CRD_RELEASES:-}" ]; then
    hit=0
    for n in $CRD_RELEASES; do case "$ref" in *"$n"*) hit=1 ;; esac; done
    [ "$hit" = 1 ] || continue
  fi
  echo "helm-crds: $ref $ver"
  # 2 = the chart could not be fetched, 1 = a CRD could not be applied.
  # A chart this repo cannot fetch is usually one it also cannot install, and
  # most carry no CRDs at all (alert-webhook sits in the helmfile at a version
  # the repo index does not carry) -- so that is a warning, and failing to apply
  # a CRD that was read is not.
  if sh script/apply-crds.sh "$ref" "$ver"; then :
  elif [ $? = 2 ]; then echo "unfetched $ref" >> "$status"
  else echo "failed $ref" >> "$status"
  fi
done < "$charts"

unfetched=$(sed -n 's/^unfetched //p' "$status" | tr '\n' ' ')
failed=$(sed -n 's/^failed //p' "$status" | tr '\n' ' ')
[ -z "$unfetched" ] || echo "helm-crds: could not fetch (no CRDs applied from): $unfetched" >&2
if [ -n "$failed" ]; then
  echo "helm-crds: FAILED to apply CRDs for: $failed" >&2
  exit 1
fi
