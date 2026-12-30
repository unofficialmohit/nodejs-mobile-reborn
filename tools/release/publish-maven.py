#!/usr/bin/env python3
"""Publish the AAR of a release on Maven Central.

maven.yml calls this. The AAR is the one from the release on GitHub, so both places
have the same file, and it has passed the tests. Maven Central also wants a
description, the sources, and a signature for each file. They are made here.

A version on Maven Central can never be changed or deleted. If this one is there
already, nothing happens, so it does no harm to run this again.

Usage:
  tools/release/publish-maven.py 1.0.0 --files dist --source released

--files is a folder with the files of the release.
--source is a folder with this project as it was at that release.

Environment: MAVEN_CENTRAL_USERNAME and MAVEN_CENTRAL_PASSWORD, which are the two
halves of a token from central.sonatype.com, SIGNING_KEY, and SIGNING_KEY_PASSWORD if
the key has one. docs/updates-and-releases.md says how to get them.
"""
import argparse
import base64
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zipfile

CENTRAL = 'https://central.sonatype.com/api/v1/publisher'
GROUP = 'io.github.unofficialmohit'
NAME = 'nodejs-mobile-reborn'
PROJECT = f'https://github.com/unofficialmohit/{NAME}'
LONGEST_WAIT = 60  # minutes

POM = f'''<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>{GROUP}</groupId>
  <artifactId>{NAME}</artifactId>
  <version>VERSION</version>
  <packaging>aar</packaging>
  <name>{NAME}</name>
  <description>Node.js inside an Android app.</description>
  <url>{PROJECT}</url>
  <licenses>
    <license>
      <name>MIT License</name>
      <url>{PROJECT}/blob/VERSION/LICENSE</url>
    </license>
  </licenses>
  <developers>
    <developer>
      <name>unofficialmohit</name>
      <url>https://github.com/unofficialmohit</url>
    </developer>
  </developers>
  <scm>
    <connection>scm:git:{PROJECT}.git</connection>
    <developerConnection>scm:git:{PROJECT}.git</developerConnection>
    <url>{PROJECT}</url>
    <tag>VERSION</tag>
  </scm>
</project>
'''

DOCUMENTATION = f'''The documentation of {NAME} VERSION is at
{PROJECT}/tree/VERSION
and in the comments of the sources, which Android Studio shows.
'''


class NoAnswer(Exception):
    """Maven Central did not do what it was asked."""


def ask(path, *options, longest=60, **query):
    """Send a request to Maven Central, and return the answer."""
    user, password = (os.environ[f'MAVEN_CENTRAL_{half}'].strip() for half in ('USERNAME', 'PASSWORD'))
    token = base64.b64encode(f'{user}:{password}'.encode()).decode()
    done = subprocess.run(
        ['curl', '--silent', '--show-error', '--fail-with-body', '--max-time', str(longest), '--config', '-',
         *options, f'{CENTRAL}/{path}?{urllib.parse.urlencode(query)}'],
        # Not as an option, because every program can read those.
        input=f'header = "Authorization: Bearer {token}"\n', capture_output=True, text=True)
    if done.returncode:
        raise NoAnswer(f'{done.stderr.strip()} {done.stdout.strip()}'.strip())
    return done.stdout


def insist(path, *options, **query):
    """Ask for something that changes nothing, for ten minutes if necessary."""
    for left in range(19, -1, -1):
        try:
            return json.loads(ask(path, *options, **query))
        except (NoAnswer, ValueError) as error:
            print(f'Maven Central: {error}', flush=True)
            # It does not know the token, or the token may not do this.
            if not left or re.search(r'error: 40[13]\b', str(error)):
                raise NoAnswer(str(error)) from error
            time.sleep(30)


def is_published(version):
    return insist('published', namespace=GROUP, name=NAME, version=version)['published']


def make_files(version, files, source, folder):
    """Write what Maven Central wants to have, except for the signatures and checksums."""
    start = f'{NAME}-{version}'
    (folder / f'{start}.aar').write_bytes((files / f'{start}.aar').read_bytes())
    (folder / f'{start}.pom').write_text(POM.replace('VERSION', version), encoding='utf-8')
    java = source / 'platforms/android/library/src/main/java'
    with zipfile.ZipFile(folder / f'{start}-sources.jar', 'w', zipfile.ZIP_DEFLATED) as jar:
        for file in sorted(java.rglob('*.java')):
            jar.write(file, file.relative_to(java))
        jar.write(source / 'LICENSE', 'LICENSE')
        jar.write(files / 'THIRD-PARTY-LICENSES.txt', 'THIRD-PARTY-LICENSES.txt')
    with zipfile.ZipFile(folder / f'{start}-javadoc.jar', 'w', zipfile.ZIP_DEFLATED) as jar:
        jar.writestr('README.md', DOCUMENTATION.replace('VERSION', version))


def sign(files):
    """Write the signature of each file next to it, with the ending .asc."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        def gpg(*options, send):
            done = subprocess.run(['gpg', '--homedir', home, '--batch', '--pinentry-mode', 'loopback', *options],
                                  input=send, capture_output=True, text=True)
            if done.returncode:
                sys.exit(f'error: signing did not work\n{done.stderr.strip()}')

        try:
            gpg('--import', send=os.environ['SIGNING_KEY'].strip() + '\n')
            for file in files:
                gpg('--passphrase-fd', '0', '--armor', '--detach-sign', str(file),
                    send=os.environ.get('SIGNING_KEY_PASSWORD', '').strip())
        finally:
            subprocess.run(['gpgconf', '--homedir', home, '--kill', 'all'], capture_output=True)


def pack(version, files, source, bundle):
    """Write everything that Maven Central needs into one zip file."""
    with tempfile.TemporaryDirectory() as name:
        folder = pathlib.Path(name)
        make_files(version, files, source, folder)
        made = sorted(folder.iterdir())
        sign(made)
        for file in made:
            for kind in ('md5', 'sha1'):
                checksum = hashlib.new(kind, file.read_bytes()).hexdigest()
                file.with_name(f'{file.name}.{kind}').write_text(checksum)
        with zipfile.ZipFile(bundle, 'w') as archive:
            for file in sorted(folder.iterdir()):
                archive.write(file, f'{GROUP.replace(".", "/")}/{NAME}/{version}/{file.name}')


def wait(deployment, version):
    """Wait until Maven Central has checked and published it."""
    state = None
    for _ in range(LONGEST_WAIT * 2):
        answer = insist('status', '--request', 'POST', id=deployment)
        if answer['deploymentState'] != state:
            state = answer['deploymentState']
            print(f'{time.strftime("%H:%M")} {state}', flush=True)
        if state == 'PUBLISHED':
            return
        if state == 'FAILED':
            # An earlier try may have got through although its answer was lost.
            if is_published(version):
                return
            sys.exit(f'error: Maven Central refused it\n{json.dumps(answer.get("errors"), indent=2)}')
        time.sleep(30)
    if state != 'PUBLISHING':
        sys.exit(f'error: after {LONGEST_WAIT} minutes it is still {state}, see {CENTRAL.split("/api")[0]}/publishing')
    print('::notice::Maven Central accepted it, and is still copying it. Apps can use it soon.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('version')
    parser.add_argument('--files', type=pathlib.Path, required=True)
    parser.add_argument('--source', type=pathlib.Path, required=True)
    options = parser.parse_args()
    version = options.version
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        sys.exit(f'error: {version!r} is not a version like 1.0.0')
    try:
        if is_published(version):
            print(f'{version} is already on Maven Central.')
            return
        with tempfile.TemporaryDirectory() as folder:
            bundle = pathlib.Path(folder) / f'{NAME}-{version}.zip'
            pack(version, options.files, options.source, bundle)
            print(f'Sending {bundle.stat().st_size / 1e6:.0f} MB', flush=True)
            # Only once. If just the answer got lost, a second one would be refused.
            deployment = ask('upload', '--form', f'bundle=@{bundle}', longest=1200,
                             name=f'{NAME} {version}', publishingType='AUTOMATIC').strip()
        print(f'Maven Central calls it {deployment}', flush=True)
        wait(deployment, version)
    except NoAnswer as error:
        sys.exit(f'error: Maven Central: {error}')
    print(f'Published {GROUP}:{NAME}:{version}')


if __name__ == '__main__':
    main()
