#!/usr/bin/env python3
"""Save what was changed in a Node.js source tree back into engine/.

Work in a tree made by tools/engine/get-source.sh, commit there, then run this.
Each file that differs from the Node.js release goes to one place:

  - to the patch in engine/changes/ that already touches it
  - to engine/additions/, if Node.js has no such file
  - to the patch you choose for it with --put, which may be a new one

engine/source-hash.txt is updated to match. A patch keeps its author, date and
description, so one that did not change comes out byte for byte the same.

Usage:
  tools/engine/save-changes.py FOLDER [--put src/node.cc=18-my-change ...]
"""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENGINE = ROOT / 'engine'
CHANGES = ENGINE / 'changes'
ADDITIONS = ENGINE / 'additions'
NOBODY = {'NAME': 'node-js-mobile-reborn', 'EMAIL': 'node-js-mobile-reborn@invalid'}


def git(folder, *args, stdin=None, **env):
    """Run git and return what it prints, as bytes.

    The user's own git settings are left out: some of them change how patches
    are written.
    """
    env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull, **env}
    done = subprocess.run(['git', '-C', folder, *args], input=stdin, env=env, capture_output=True)
    if done.returncode:
        sys.exit(f'error: git {args[0]} failed\n{done.stderr.decode(errors="replace")}')
    return done.stdout


def lines(output):
    return output.decode().splitlines()


class Patch:
    """A file in engine/changes/. It need not exist yet."""

    def __init__(self, name):
        self.file = CHANGES / name
        self.paths = {}  # path in the source tree -> None if deleted, else (mode, blob)
        if self.file.exists():
            self.read()
        else:
            self.message = 'mobile: ' + re.sub(r'^\d+-', '', self.file.stem).replace('-', ' ')
            self.author = {}
            self.touches = set()

    def read(self):
        content = self.file.read_bytes()
        self.touches = {p.decode() for p in re.findall(rb'^diff --git a/.* b/(.*)$', content, re.M)}
        with tempfile.TemporaryDirectory() as tmp:
            body = pathlib.Path(tmp, 'body')
            # The same parser that `git am` uses.
            head = dict(line.split(': ', 1) for line in lines(
                git(ROOT, 'mailinfo', body, os.devnull, stdin=content)) if line)
            text = body.read_text().strip('\n')
        self.message = head['Subject'] + (f'\n\n{text}' if text else '')
        self.author = {'GIT_AUTHOR_NAME': head['Author'], 'GIT_AUTHOR_EMAIL': head['Email'],
                       'GIT_AUTHOR_DATE': head['Date'], 'GIT_COMMITTER_DATE': head['Date']}


def load_patches(choices):
    """Return every patch, in order, and which one each path belongs to."""
    for choice in choices:
        if not re.fullmatch(r'[^=]+=\d\d-[a-z0-9-]+(\.patch)?', choice):
            sys.exit(f'error: --put {choice}: expected something like src/node.cc=18-my-change')
    chosen = {path: name.removesuffix('.patch') + '.patch'
              for path, name in (choice.split('=') for choice in choices)}
    names = {f.name for f in CHANGES.glob('*.patch')} | set(chosen.values())
    patches = {name: Patch(name) for name in sorted(names)}
    owner = {}
    for patch in patches.values():
        for path in patch.touches:
            if path in owner:
                sys.exit(f'error: {path} is in both {owner[path].file.name} and {patch.file.name}')
            owner[path] = patch
    owner.update({path: patches[name] for path, name in chosen.items()})
    return list(patches.values()), owner


def compare(source, node, owner):
    """Hand each difference to its patch. Return the files Node.js does not have."""
    added, homeless = {}, []
    for line in lines(git(source, 'diff-tree', '-r', '--no-renames', node, 'HEAD')):
        details, path = line.split('\t', 1)
        _, mode, _, blob, status = details.split()
        entry = None if status == 'D' else (mode, blob)
        if path in owner:
            owner[path].paths[path] = entry
        elif status == 'A':
            added[path] = entry
        else:
            homeless.append(path)
    if homeless:
        sys.exit('error: no patch has these files yet. Choose one with --put PATH=NN-name:\n  '
                 + '\n  '.join(homeless))
    return added


def check(patches, owner, added):
    """Refuse anything that would leave engine/ in a state that cannot be applied."""
    for patch in patches:
        if not patch.paths:
            sys.exit(f'error: nothing is left of {patch.file.name}. If Node.js now has this '
                     'change itself, delete the file and run this again.')

    def listed(*options):
        return set(lines(git(ADDITIONS, 'ls-files', *options, '.')))

    both = sorted(listed() & set(owner))
    if both:
        sys.exit('error: these are in engine/additions/ and in a patch: ' + ', '.join(both))
    # A file that git does not know yet would be lost if it were deleted below.
    forgotten = sorted(listed('--others', '--exclude-standard') - set(added))
    if forgotten:
        sys.exit('error: these are in engine/additions/ but not in the source tree. Add them '
                 'there, or delete them:\n  ' + '\n  '.join(forgotten))
    return sorted(listed() - set(added))


def write_patches(source, node, patches):
    # One commit per patch, made in a separate index: checking out all of Node.js
    # for each would take minutes.
    committer = {f'GIT_COMMITTER_{k}': v for k, v in NOBODY.items()}
    nobody = {f'GIT_AUTHOR_{k}': v for k, v in NOBODY.items()}
    written = {}
    with tempfile.TemporaryDirectory() as tmp:
        index = {'GIT_INDEX_FILE': os.path.join(tmp, 'index')}
        git(source, 'read-tree', node, **index)
        parent = node
        for patch in patches:
            # Mode 0 removes the file.
            entries = ''.join('{} {}\t{}\n'.format(*(entry or ('0', '0' * 40)), path)
                              for path, entry in patch.paths.items())
            git(source, 'update-index', '--index-info', stdin=entries.encode(), **index)
            # --missing-ok, or git would download each file a light tree left out.
            tree = lines(git(source, 'write-tree', '--missing-ok', **index))[0]
            parent = lines(git(source, 'commit-tree', tree, '-p', parent,
                               stdin=(patch.message + '\n').encode(),
                               **{**committer, **nobody, **patch.author}))[0]
            # These options keep out everything that depends on the tree or on
            # the other patches: hash lengths, commit ids, counters, git's version.
            written[patch.file] = git(
                source, '-c', 'core.abbrev=10', 'format-patch', '-1', '--stdout', '--no-renames',
                '--no-numbered', '--zero-commit', '--no-signature', parent)
    # Only now, when all of them worked.
    for file, content in written.items():
        file.write_bytes(content)


def write_additions(source, added, gone):
    for path in gone:
        (ADDITIONS / path).unlink(missing_ok=True)
        print(f'Removed engine/additions/{path}, which is no longer in the source tree')
    for path, (mode, blob) in added.items():
        file = ADDITIONS / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(git(source, 'cat-file', 'blob', blob))
        file.chmod(0o755 if mode == '100755' else 0o644)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', type=pathlib.Path)
    parser.add_argument('--put', action='append', default=[], metavar='PATH=NN-name')
    args = parser.parse_args()
    source = args.folder.resolve()

    unsaved = git(source, 'status', '--porcelain', '--untracked-files=no').decode()
    if unsaved:
        sys.exit(f'error: commit these in {source} first:\n{unsaved}')

    version = (ENGINE / 'node-version.txt').read_text().strip()
    node = lines(git(source, 'rev-parse', '--verify', f'{version}^{{commit}}'))[0]
    patches, owner = load_patches(args.put)
    added = compare(source, node, owner)
    gone = check(patches, owner, added)
    write_patches(source, node, patches)
    write_additions(source, added, gone)
    tree = lines(git(source, 'rev-parse', 'HEAD^{tree}'))[0]
    (ENGINE / 'source-hash.txt').write_text(tree + '\n')
    print(f'Saved {len(patches)} patches and {len(added)} added files. The hash is {tree}.')


if __name__ == '__main__':
    main()
