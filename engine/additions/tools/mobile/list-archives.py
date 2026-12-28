#!/usr/bin/env python3
"""Print the static libraries that make up Node.js, one path per line.

gyp works out which archives the `node` executable links, so the iOS framework
reads that list from the generated makefile. A hand-written list would break
every time upstream splits a library in two.

Usage: tools/mobile/list-archives.py out/node.target.mk
"""
import pathlib
import re
import sys


def node_archives(makefile):
    # Join continued lines, then take the archives from "...: LD_INPUTS := ...".
    text = makefile.replace('\\\n', ' ')
    m = re.search(r'^\$\(builddir\)/node: LD_INPUTS := (.*)$', text, re.M)
    if not m:
        raise ValueError('no LD_INPUTS for the node target')
    libs = [w for w in m.group(1).split() if w.endswith('.a')]
    return list(dict.fromkeys(libs))


if __name__ == '__main__':
    libs = node_archives(pathlib.Path(sys.argv[1]).read_text())
    if not libs:
        sys.exit('error: the node target links no static libraries')
    print('\n'.join(libs))
