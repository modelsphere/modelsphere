#!/bin/sh
# Usage: helm-crds.sh <helmfile args...>
#
# Apply the CustomResourceDefinitions carried by every installed release's
# chart. See the helm-crds target in the Makefile for why this exists.
#
# CRD_RELEASES in the environment narrows it to charts matching those words.
set -eu

# No `2>/dev/null` and no unchecked pipeline: a failure to enumerate has to be
# loud. The first version of this swallowed helmfile's stderr and let a broken
# environment through as "nothing to do", which is the very shape of failure
# this target exists to remove.
if ! json=$(helmfile "$@" list --output json); then
  echo "helm-crds: could not list releases (see helmfile's error above)" >&2
  exit 1
fi

charts=$(mktemp)
parsed=$(mktemp)
filtered=$(mktemp)
status=$(mktemp)
clean() { rm -f "$charts" "$parsed" "$filtered" "$status"; }
trap clean EXIT

if ! command -v python3 >/dev/null 2>&1; then
  echo "helm-crds: needs python3 to read helmfile's release list" >&2
  exit 1
fi
# Into a file of its own and checked on its own: in a pipeline, plain sh reports
# the last command's status, so a python failure would surface later as "no
# installed releases", which names the wrong cause.
if ! printf '%s' "$json" | python3 -c '
import json, sys
for r in json.load(sys.stdin):
    if r.get("installed"):
        print(r["chart"], r["version"])
' > "$parsed"; then
  echo "helm-crds: could not read the release list helmfile printed" >&2
  exit 1
fi
sort -u "$parsed" > "$charts"

# CRD_RELEASES narrows the list here, once, so everything after -- the
# duplicate warning, whether repositories are needed, the applies -- sees the
# same charts. set -f: the words are split but must not be globbed, or `kube*`
# would match files in the current directory before it reached the case.
if [ -n "${CRD_RELEASES:-}" ]; then
  : > "$filtered"
  while read -r ref ver; do
    hit=0
    set -f
    for n in $CRD_RELEASES; do case "$ref" in *"$n"*) hit=1 ;; esac; done
    set +f
    [ "$hit" = 0 ] || echo "$ref $ver" >> "$filtered"
  done < "$charts"
  cp "$filtered" "$charts"
  if [ ! -s "$charts" ]; then
    echo "helm-crds: CRD_RELEASES='$CRD_RELEASES' matches no installed chart" >&2
    exit 1
  fi
fi

# 2. One chart at two versions: both are applied, in sort order, so whichever
# sorts last decides the CRD. Nothing in this repo does that today; say so if
# an environment ever does.
dup=$(awk '{print $1}' "$charts" | uniq -d)
if [ -n "$dup" ]; then
  echo "helm-crds: warning: installed at more than one version, the last applied wins:" $dup >&2
fi

if [ ! -s "$charts" ]; then
  echo "helm-crds: this environment has no installed releases -- wrong ENV?" >&2
  exit 1
fi

# `helm pull repo/chart` resolves the alias against the user's helm
# configuration, and nothing up to this point registers one: `helmfile list`
# does not, and helmfile only adds the repositories when it applies -- which is
# after this. Without it the first run on a new machine reports "repo
# modelsphere not found" for every chart.
#
# Only when some chart actually is a repo/chart alias, though. An offline
# environment still declares the modelsphere repository (chartRepo, for charts
# missing from chartsDir), and `helm repo add` fetches its index -- which an
# air-gapped machine cannot, and would fail the bootstrap for charts that are
# all local .tgz files anyway.
needs_repos=0
while read -r ref ver; do
  case "$ref" in
    oci://*) ;;
    *) [ -e "$ref" ] || needs_repos=1 ;;
  esac
done < "$charts"
if [ "$needs_repos" = 1 ]; then
  helmfile "$@" repos >/dev/null
fi

: > "$status"
while read -r ref ver; do
  [ -n "$ref" ] || continue
  echo "helm-crds: $ref $ver"
  # 2 = the chart could not be fetched, 1 = a CRD could not be applied.
  # A chart this repo cannot fetch is usually one it also cannot install, and
  # most carry no CRDs at all (alert-webhook sits in the helmfile at a version
  # the repo index does not carry) -- so that is a warning, and failing to apply
  # a CRD that was read is not.
  # </dev/null: the loop reads the chart list from stdin, and anything below
  # that reads it -- a credential prompt from an OCI registry -- would eat the
  # rest of the list without a word.
  set +e
  sh script/apply-crds.sh "$ref" "$ver" </dev/null
  rc=$?
  set -e
  case "$rc" in
    0) ;;
    2) echo "unfetched $ref" >> "$status" ;;
    *) echo "failed $ref" >> "$status" ;;
  esac
done < "$charts"

unfetched=$(sed -n 's/^unfetched //p' "$status" | tr '\n' ' ')
failed=$(sed -n 's/^failed //p' "$status" | tr '\n' ' ')
[ -z "$unfetched" ] || echo "helm-crds: could not fetch (no CRDs applied from): $unfetched" >&2
if [ -n "$failed" ]; then
  echo "helm-crds: FAILED to apply CRDs for: $failed" >&2
  exit 1
fi
