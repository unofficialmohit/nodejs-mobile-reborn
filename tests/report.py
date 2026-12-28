#!/usr/bin/env python3
"""Say which JavaScript tests passed and which failed, and why.

Reads the steps that nodejs-project/run.js reports. They may be anywhere in a
log: every line with a step in it counts, whatever is in front of it.

On GitHub, each failure is also marked at its line in the test file, and the page
of the workflow run gets a summary. The exit code is 1 unless every test passed
or was skipped, and the last one was reached.

Usage: tests/report.py NAME LOG        (- reads the log from the standard input)
"""
import json
import os
import pathlib
import re
import sys

PROJECT = 'tests/on-device/nodejs-project'
CRASHED = ('Node.js crashed, hung or stopped during this test. '
           'The tests after it did not run.')
NOTHING = ('No test ran. Either the app did not start or Node.js did not. '
           'The reason is further up in the log.')


def read(lines):
    """Return what run.js said about itself, and its tests in order."""
    about, tests, complete = {}, [], False
    for line in lines:
        at = line.find('{"step":')
        if at < 0:
            continue
        try:
            step, _ = json.JSONDecoder().raw_decode(line[at:])
        except ValueError:
            continue  # cut off by a crash
        if step['step'] == 'begin':
            about, tests, complete = step, [], False
        elif step['step'] == 'start':
            tests.append({**step, 'step': 'fail', 'error': CRASHED})
        elif step['step'] == 'end':
            complete = True
        elif tests:
            tests[-1] = step
    if not tests:
        tests.append({'step': 'fail', 'area': 'all', 'name': 'the tests start', 'error': NOTHING})
    elif not complete and tests[-1].get('error') != CRASHED:
        tests.append({**tests[-1], 'step': 'fail', 'error': CRASHED.replace('during', 'after')})
    return about, tests


def place(test):
    """Return the file and line where a test failed, as far as known."""
    found = re.search(r'nodejs-project/(tests/[\w.-]+):(\d+)', test['error'])
    if found:
        return f'{PROJECT}/{found[1]}', found[2]
    # A crash or a test without end leaves no line, so point at the whole test.
    file = pathlib.Path(__file__).parents[1] / PROJECT / 'tests' / f'{test["area"]}.js'
    if not file.exists():
        return f'{PROJECT}/run.js', None
    lines = file.read_text(encoding='utf-8').split('\n')
    return (f'{PROJECT}/tests/{file.name}',
            next((str(n) for n, line in enumerate(lines, 1) if f"'{test['name']}'" in line), None))


def annotation(title, error, file=None, line=None):
    """Return the command that makes GitHub show an error, at its line if known."""
    def escape(text, more=''):
        for char in '%\r\n' + more:
            text = text.replace(char, f'%{ord(char):02X}')
        return text

    where = f'file={escape(file, ":,")},' if file else ''
    where += f'line={line},' if line else ''
    return f'::error {where}title={escape(title, ":,")}::{escape(error)}'


def summary(name, about, tests):
    """Return the text for the page of the workflow run, in Markdown."""
    failed = [test for test in tests if test['step'] == 'fail']
    passed = [test for test in tests if test['step'] == 'pass']
    skipped = len(tests) - len(failed) - len(passed)
    title = f'❌ {name}: {len(failed)} failed' if failed else f'✅ {name}: all tests passed'
    out = [f'## {title}', '',
           f'{len(passed)} passed, {len(failed)} failed, {skipped} skipped. '
           f'Node.js {about.get("node", "did not start")}, {about.get("platform", "")}'.rstrip(', ')]
    for test in failed:
        file, line = place(test)
        out += ['', f'### {test["area"]}: {test["name"]}', '',
                f'`{file}{":" + line if line else ""}`', '',
                '````', test['error'], '````']
    return '\n'.join(out) + '\n'


def main():
    name, log = sys.argv[1:]
    if log == '-':
        about, tests = read(sys.stdin)
    else:
        path = pathlib.Path(log)
        text = path.read_text(encoding='utf-8', errors='replace') if path.exists() else ''
        about, tests = read(text.split('\n'))

    marks = {'pass': 'ok  ', 'skip': 'skip', 'fail': 'FAIL'}
    area = None
    for test in tests:
        if test['area'] != area:
            area = test['area']
            print(f'\n{area}')
        more = f' ({test["reason"]})' if test['step'] == 'skip' else ''
        print(f'  {marks[test["step"]]}  {test["name"]}{more}')
        if test['step'] == 'fail':
            print('\n' + re.sub('(?m)^(?=.)', ' ' * 8, test['error']) + '\n')
    text = summary(name, about, tests)
    print('\n' + text.splitlines()[0].removeprefix('## '))
    print(text.splitlines()[2])

    failed = [test for test in tests if test['step'] == 'fail']
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        for test in failed:
            title = f'{name}: {test["area"]}: {test["name"]}'
            print(annotation(title, test['error'], *place(test)))
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as file:
            file.write(text + '\n')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
