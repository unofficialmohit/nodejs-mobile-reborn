#!/usr/bin/env python3
"""Point Package.swift at a published framework, or back at a local build.

The pod follows, because its podspec reads the same two values.

Usage:
  tools/release/set-swift-download.py URL CHECKSUM
  tools/release/set-swift-download.py local
"""
import pathlib
import re
import sys

PACKAGE = pathlib.Path(__file__).resolve().parents[2] / 'Package.swift'


def main():
    if sys.argv[1:] == ['local']:
        values = ('', '')
    elif len(sys.argv) == 3 and re.fullmatch(r'[0-9a-f]{64}', sys.argv[2]):
        values = sys.argv[1:]
    else:
        sys.exit(__doc__)
    text = PACKAGE.read_text()
    for name, value in zip(('releaseURL', 'releaseChecksum'), values):
        text, count = re.subn(rf'^let {name} = ".*"$', f'let {name} = "{value}"', text, flags=re.M)
        if count != 1:
            sys.exit(f'error: {name} not found in Package.swift')
    PACKAGE.write_text(text)


if __name__ == '__main__':
    main()
