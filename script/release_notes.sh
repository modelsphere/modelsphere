#!/bin/sh
# Usage: release_notes.sh <tag> <VERSION file> <CHANGELOG.md>
#
# Print the CHANGELOG.md section for <tag>, after checking that the tag, VERSION
# and CHANGELOG.md agree. Any disagreement is an error: a release whose number
# the tree does not carry, or that has no notes, is one nobody can trace back.
# Used by .github/workflows/release.yaml; runs the same way locally.
set -eu
tag=$1 version_file=$2 changelog=$3

case "$tag" in
  v[0-9]*.[0-9]*.[0-9]*) ;;
  *) echo "release_notes: '$tag' is not a vX.Y.Z tag" >&2; exit 1 ;;
esac
version=${tag#v}

file_version=$(tr -d '[:space:]' < "$version_file")
if [ "$file_version" != "$version" ]; then
  echo "release_notes: tag $tag, but VERSION says '$file_version'" >&2
  exit 1
fi

# The section runs from "## [X.Y.Z]" to the next "## [" heading or the link
# references at the end of the file. index() rather than a regex: the dots in
# a version are not wildcards.
notes=$(awk -v head="## [$version]" '
  index($0, head) == 1      { on = 1; next }
  on && /^## \[/            { exit }
  on && /^\[[^]]+\]: /      { exit }
  on                        { print }
' "$changelog")

if ! printf '%s' "$notes" | grep -q '[^[:space:]]'; then
  echo "release_notes: $changelog has no section for $version" >&2
  exit 1
fi
printf '%s\n' "$notes"
