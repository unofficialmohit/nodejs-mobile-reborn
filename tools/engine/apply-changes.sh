#!/usr/bin/env bash
# Add engine/ to a Node.js source tree: the patches in engine/changes/ in the
# order of their numbers, then the files in engine/additions/. The result must
# have the hash in engine/source-hash.txt, so that a build can only ever compile
# what this repository describes.
#
# get-source.sh runs this. Run it yourself to carry on after a conflict: patches
# that are already in the tree are skipped.
#
# Usage: tools/engine/apply-changes.sh [folder]      # default build/node-source
#
# Environment:
#   ANY_HASH=1     report another hash instead of failing
#   PATCHED_NODE   the Node.js version the patches were made for, when it is
#                  not the one in the last commit
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
SOURCE=$(cd -- "${1:-"$ROOT/build/node-source"}" && pwd)
CHANGES=$ROOT/engine/changes
ADDITIONS=$ROOT/engine/additions
NODE=$(cat "$ROOT/engine/node-version.txt")
WORK=$(git -C "$SOURCE" rev-parse --absolute-git-dir)

if [ -d "$WORK/rebase-apply" ]; then
  echo "error: finish the patch in progress first: git -C $SOURCE am --continue" >&2
  exit 1
fi

# To merge a patch made for another release, git needs the files as they were in
# that release. Until the new version is committed, git still knows the old one.
from=${PATCHED_NODE:-$(git -C "$ROOT" show HEAD:engine/node-version.txt 2> /dev/null || true)}
if [ -n "$from" ] && [ "$from" != "$NODE" ]; then
  echo "Downloading the patched files as they were in $from..."
  git -C "$SOURCE" fetch -q --depth 1 --filter=blob:none origin tag "$from" --no-tags
  sed -n 's#^diff --git a/.* b/##p' "$CHANGES"/*.patch | sort -u | while IFS= read -r file; do
    git -C "$SOURCE" rev-parse -q --verify "$from:$file" || true
  done > "$WORK/old-files"
  git -C "$SOURCE" -c fetch.negotiationAlgorithm=noop fetch -q --no-tags \
    --no-write-fetch-head --filter=blob:none --stdin origin < "$WORK/old-files"
fi

done_before=$(git -C "$SOURCE" log --format=%s)
in_tree() { grep -qxF -- "$1" <<< "$done_before"; }

count=0
for patch in "$CHANGES"/*.patch; do
  title=$(git mailinfo /dev/null /dev/null < "$patch" | sed -n 's/^Subject: //p')
  if in_tree "$title"; then continue; fi
  if ! git -C "$SOURCE" am -q --3way --keep-cr --whitespace=nowarn "$patch" \
      > "$WORK/am.log" 2>&1; then
    {
      echo "CONFLICT in engine/changes/$(basename -- "$patch")"
      git -C "$SOURCE" diff --name-only --diff-filter=U | sed 's/^/  /'
      grep '^error: ' "$WORK/am.log" | sed 's/^/  /' || true
      echo "Fix the files in $SOURCE, then run:"
      echo "  git -C $SOURCE add -u && git -C $SOURCE am --continue"
      echo "  ${ANY_HASH:+ANY_HASH=$ANY_HASH }tools/engine/apply-changes.sh $SOURCE"
    } >&2
    exit 1
  fi
  count=$((count + 1))
done
echo "Applied $count patches."

title="mobile: add the files in engine/additions"
if ! in_tree "$title"; then
  # git makes the list, so that an ignored file such as .DS_Store cannot get
  # into the source and change its hash.
  list=$WORK/additions
  git -C "$ADDITIONS" ls-files -z --cached --others --exclude-standard . > "$list"
  tar -C "$ADDITIONS" -cf - --null -T "$list" | tar -C "$SOURCE" -xf -
  git -C "$SOURCE" add -f --sparse --pathspec-from-file="$list" --pathspec-file-nul
  git -C "$SOURCE" commit -q -m "$title"
fi

hash=$(git -C "$SOURCE" rev-parse 'HEAD^{tree}')
expected=$(cat "$ROOT/engine/source-hash.txt")
if [ "$hash" = "$expected" ]; then
  echo "OK: $SOURCE has the expected hash $hash"
elif [ "${ANY_HASH:-0}" = 1 ]; then
  echo "The hash is $hash. It was not compared with engine/source-hash.txt."
else
  echo "error: the hash is $hash, but engine/source-hash.txt says $expected" >&2
  echo "If you changed engine/ on purpose, run this again with ANY_HASH=1 and then" >&2
  echo "tools/engine/save-changes.py $SOURCE" >&2
  exit 1
fi
