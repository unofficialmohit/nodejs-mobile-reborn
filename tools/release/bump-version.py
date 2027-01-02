#!/usr/bin/env python3
"""Set the library version for a new release.

The library has its own version (the VERSION file), separate from Node's. Every
Node.js LTS update raises the minor number by one, so 1.4.0 becomes 1.5.0, and
nothing published before is ever replaced: an app pinned to 1.4.0 keeps the
exact binary it was built with. The React Native package takes over every version.

Usage:
  tools/release/bump-version.py minor|patch|major [--node v26.16.0] [--taken 1.5.0 ...]

--node also changes engine/node-version.txt.
--taken lists versions already tagged; they are skipped rather than reused.
Prints the new version.
"""
import argparse
import datetime
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def next_version(current, part, taken=()):
    major, minor, patch = (int(n) for n in current.split('.'))
    while True:
        if part == 'major':
            major, minor, patch = major + 1, 0, 0
        elif part == 'minor':
            minor, patch = minor + 1, 0
        else:
            patch += 1
        v = f'{major}.{minor}.{patch}'
        if v not in taken:
            return v


def sub_once(text, pattern, repl, what):
    text, n = re.subn(pattern, repl, text, count=1, flags=re.M)
    if n != 1:
        sys.exit(f'error: could not find {what}')
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('part', choices=['major', 'minor', 'patch'])
    ap.add_argument('--node', help='Node.js tag this release is built from')
    ap.add_argument('--taken', nargs='*', default=[], help='versions already tagged')
    ap.add_argument('--root', type=pathlib.Path, default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args()
    root = a.root

    taken = {t[1:] if t.startswith('v') else t for t in a.taken}
    version_file = root / 'VERSION'
    old = version_file.read_text().strip()
    new = next_version(old, a.part, taken)

    node_file = root / 'engine/node-version.txt'
    old_node = node_file.read_text().strip()
    node = a.node or old_node
    m = re.match(r'^v(\d+)\.(\d+)\.(\d+)$', node)
    if not m:
        sys.exit(f'error: {node!r} is not a release tag like v26.15.1')
    node_file.write_text(node + '\n')

    header = root / 'engine/additions/src/mobile/version.h'
    text = header.read_text()
    for name, value in zip(('MAJOR', 'MINOR', 'PATCH'), new.split('.')):
        text = sub_once(text, rf'^(#define NODE_MOBILE_{name}_VERSION )\d+$',
                        rf'\g<1>{value}', f'NODE_MOBILE_{name}_VERSION')
    header.write_text(text)
    version_file.write_text(new + '\n')

    changelog = root / 'CHANGELOG.md'
    text = changelog.read_text()
    if node != old_node:
        news = f'https://github.com/nodejs/node/blob/main/doc/changelogs/CHANGELOG_V{m[1]}.md#{node[1:]}'
        note = f'Node.js {node} instead of {old_node}. See [what is new in it]({news}).'
    else:
        changes = f'https://github.com/unofficialmohit/nodejs-mobile-reborn/compare/{old}...{new}'
        note = f'Node.js is the same as in {old}. See [what else has changed]({changes}).'
    entry = f'## {new} ({datetime.date.today().isoformat()})\n\n- {note}\n\n'
    at = text.find('\n## ')
    text = text + '\n' + entry if at < 0 else text[:at + 1] + entry + text[at + 1:]
    changelog.write_text(text)
    print(new)


if __name__ == '__main__':
    main()
