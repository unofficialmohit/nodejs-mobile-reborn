#!/usr/bin/env python3
"""Find the newest Node.js LTS release and say whether this repo is behind it.

LTS status comes from nodejs.org/dist/index.json, the only machine-readable
source for it: a GitHub release does not say whether its line is LTS yet. The
tag is then confirmed on github.com/nodejs/node, because that is what gets
built.

"Newest LTS" is the highest version on the highest LTS major. While v26 is the
current LTS, a v24 maintenance release is therefore ignored, and when v27
becomes LTS the library moves to it.

Usage:
  tools/release/find-lts.py latest                  # print the newest LTS tag
  tools/release/find-lts.py check                   # key=value lines for CI
  tools/release/find-lts.py check --node v26.16.0   # same, for a tag you choose

Options (for tests): --index FILE, --base TAG, --skip-tag-check
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX_URL = 'https://nodejs.org/dist/index.json'
UPSTREAM = 'https://github.com/nodejs/node.git'
TAG_RE = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')


def parse(tag):
    """v26.15.1 -> (26, 15, 1). Prereleases (v27.0.0-alpha...) return None."""
    m = TAG_RE.match(tag)
    return tuple(int(n) for n in m.groups()) if m else None


def newest_lts(index):
    tags = [r['version'] for r in index if r.get('lts') and parse(r['version'])]
    if not tags:
        raise ValueError('no LTS release in the index')
    return max(tags, key=parse)


def load_index(path):
    if path:
        return json.loads(pathlib.Path(path).read_text())
    with urllib.request.urlopen(INDEX_URL, timeout=60) as r:
        return json.load(r)


def tag_exists(tag):
    out = subprocess.run(['git', 'ls-remote', '--tags', UPSTREAM, f'refs/tags/{tag}'],
                         capture_output=True, text=True, check=True).stdout
    return bool(out.strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['latest', 'check'])
    ap.add_argument('--node', default='', help='use this tag instead of the newest LTS')
    ap.add_argument('--index', help='read the release index from a file')
    ap.add_argument('--base', help='use this instead of engine/node-version.txt')
    ap.add_argument('--skip-tag-check', action='store_true')
    a = ap.parse_args()

    tag = a.node.strip()
    if tag:
        if not parse(tag):
            sys.exit(f'error: {tag!r} is not a release tag like v26.15.1')
    else:
        tag = newest_lts(load_index(a.index))
    if a.command == 'latest':
        print(tag)
        return

    base = a.base or (ROOT / 'engine/node-version.txt').read_text().strip()
    if not parse(base):
        sys.exit(f'error: engine/node-version.txt holds {base!r}, not a release tag')
    # A tag chosen by hand may go backwards; the schedule never does.
    update = tag != base if a.node.strip() else parse(tag) > parse(base)
    if update and not a.skip_tag_check and not tag_exists(tag):
        sys.exit(f'error: {tag} is not a tag on {UPSTREAM}')
    print(f'current={base}')
    print(f'latest={tag}')
    print(f'update={"true" if update else "false"}')


if __name__ == '__main__':
    main()
