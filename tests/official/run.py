#!/usr/bin/env python3
"""Run the tests that Node.js itself has, with a `node` of our own.

Node.js brings about 7000 tests and a program that runs them, tools/test.py.
This gives that program our `node`, and makes sense of the result:

  - Every folder with tests is run unless LEFT_OUT says why not, so new ones are
    never forgotten. The end of the log accounts for all of them, and for the
    single tests that tools/test.py did not start.
  - Some tests cannot pass on a phone. So the question is not whether all pass,
    but whether each test that passed in the last release still does. Those are in
    the file named with --passed. If one fails, it gets two more tries, and then
    this ends with exit code 1. KNOWN names the few whose result is a matter of luck.
  - Without that file, this is the first time: nothing can have got worse yet, and
    failures are only listed. But when a third of all tests fail, it is not the
    phone that is limited; something is broken, and this ends with exit code 1.
  - The tests that pass now are written to build/test-results/. The release puts
    that list into the repository, for the next time.

Use tests/run-official.sh, which prepares everything. It first calls this with
--compile, for the tests with native code.
"""
import argparse
import ast
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from report import annotation  # noqa: E402

LEFT_OUT = {
    'addons': 'need the C++ interface of V8, which this library does not offer; '
              'node-api and js-native-api test the one that it does',
    'benchmark': 'are about the programs that measure speed',
    'cctest': 'are C++ programs of their own, made for computers',
    'doctool': 'are about the program that makes the documentation',
    'embedding': 'need another program, which embeds Node.js in its own way',
    'ffi': 'need a part that is not in this library',
    'sea': 'make single-file programs, which is not in this library',
    'system-ca': 'need changes to the certificates of the system',
    'fuzzers': 'are C++ programs that try random input for hours',
    'tick-processor': 'are about a tool that examines programs on a computer',
    'tools': 'are about the Python programs in the repository of Node.js',
    'v8-updates': 'are about debuggers for C++',
}
# Only helpers and data for the others.
NO_TESTS = {'common', 'fixtures', 'nop', 'overlapped-checker', 'testpy'}
NATIVE = ['js-native-api', 'node-api', 'sqlite']
# Tests that pass or fail by chance on one platform, and what the error says then. Such
# a failure does not count. Any other failure of the same test does.
KNOWN = {
    'Android': {
        # It stops a shell 1 ms after the start. While the shell of Android starts, it
        # answers that with exit code 143. Before and after, the signal ends it. The
        # test expects 143 only on OpenBSD, whose shell has the same origin.
        'parallel/test-child-process-exec-timeout-expire': '143 !== null',
    },
}
SECONDS = 60  # for one test; tools/test.py allows more for slow folders


class Incomplete(Exception):
    """Not all tests that should run did."""


def folders(tree):
    """Return the folders to run, and how many test files each other one has."""
    run, others = [], {}
    for folder in sorted(path for path in (tree / 'test').iterdir() if path.is_dir()):
        name = folder.name
        if name in NO_TESTS or name.startswith('.'):
            continue
        if name in LEFT_OUT:
            others[name] = sum(1 for file in folder.rglob('*') if file.match('test*.*js') or
                               file.match('test_*.py') or file.match('test_*.cc') or file.match('fuzz_*.cc'))
        elif (folder / 'testcfg.py').exists():
            run.append(name)
        else:
            sys.exit(f'error: test/{name} is new and tools/test.py does not run it. '
                     f'Add it to LEFT_OUT or NO_TESTS in {pathlib.Path(__file__).name}.')
    return run, others


def build_native(tree, compiler):
    """Compile the native code that some tests load.

    node-gyp would need a complete Node.js with its headers for each platform. The
    build files are simple enough to do without it.
    """
    for file in sorted(path for name in NATIVE for path in (tree / 'test' / name).glob('*/binding.gyp')):
        for target in ast.literal_eval(file.read_text())['targets']:
            name = target['target_name']
            library = file.parent / 'build/Release' / f'{name}.node'
            library.parent.mkdir(parents=True, exist_ok=True)
            sources = [source for source in target['sources'] if not source.endswith('.h')]
            is_cpp = any(source.endswith('.cc') for source in sources)
            done = subprocess.run(
                [*compiler, *(['-std=c++20'] if is_cpp else ['-x', 'c']),
                 *(f'-D{define}' for define in [f'NODE_GYP_MODULE_NAME={name}', 'BUILDING_NODE_EXTENSION',
                                                *target.get('defines', [])]),
                 *(f'-I{tree / path}' for path in ('src', 'deps/uv/include', 'deps/sqlite')),
                 *(f'-I{path}' for path in target.get('include_dirs', [])), *sources, '-o', library.resolve()],
                cwd=file.parent, capture_output=True, text=True)
            if done.returncode:
                print(f'Cannot compile {file.parent.relative_to(tree)}: {done.stderr[-1500:]}')


def run(tree, node, tests, jobs):
    """Run tests and return {name: (result, output)}.

    The result is ok, skip, fail, or flaky: failed, but Node.js itself says that this
    test is unreliable. main() adds those in KNOWN.
    """
    command = [sys.executable, 'tools/test.py', '--shell', node, '--progress', 'tap',
               '--flaky-tests', 'dontcare', '--timeout', str(SECONDS), '-j', str(jobs), *tests]
    results, name, stack, planned, done, rest = {}, None, None, None, 0, []
    order = ['skip', 'ok', 'flaky', 'fail']  # x.js and x.mjs have the same name: the worst counts
    with subprocess.Popen(command, cwd=tree, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace') as process:
        for line in process.stdout:
            line = line.rstrip('\n')
            found = re.match(r'(not )?ok \d+ (.+?)(?: # (skip|TODO).*)?$', line) if planned else None
            if found:
                name = found[2]
                done += 1
                result = ('skip' if found[3] == 'skip' else 'ok' if not found[1] else
                          'flaky' if found[3] == 'TODO' else 'fail')
                if name not in results or order.index(result) >= order.index(results[name][0]):
                    results[name] = [result, '']
                stack = None
                if done % 500 == 0:
                    failed = sum(1 for one in results.values() if one[0] == 'fail')
                    print(f'{done} of {planned} tests done, {failed} failed', flush=True)
            elif line.startswith('  stack: '):
                stack = []
            elif line.startswith('  ...'):
                if stack and results[name][0] == 'fail':
                    results[name][1] = '\n'.join(stack)
                stack = None
            elif stack is not None:
                stack.append(line[4:])
            elif planned is None and re.fullmatch(r'1\.\.\d+', line):
                planned = int(line[3:])
            elif not re.match(r'TAP version|  (---|duration_ms|severity|exitcode)', line):
                rest.append(line)
    if 'No tests to run.' in rest:
        return {}
    if planned is None or done < planned:
        # Nobody would notice the tests that are not in the results.
        raise Incomplete(f'tools/test.py stopped after {done} of {planned or "?"} tests:\n'
                         + '\n'.join(rest[-40:]))
    return {name: tuple(result) for name, result in results.items()}


def run_all(tree, node, tests, jobs):
    """Do the same as run(), for whole folders or for any number of tests."""
    results, web = {}, {}
    others = [name for name in tests if name.split('/')[0] != 'wpt']
    # A thousand at a time, because a command cannot be endless.
    for start in range(0, len(others), 1000):
        results.update(run(tree, node, others[start:start + 1000], jobs))
    # Before the first test in wpt starts, tools/test.py asks each file what is in
    # it. If one cannot answer, it gives up. So it gets one file at a time.
    for name in tests:
        if name == 'wpt':
            web.update({f'wpt/{file.stem}': [f'wpt/{file.stem}']
                        for file in sorted((tree / 'test/wpt').glob('test-*'))})
        elif name.startswith('wpt/'):
            web.setdefault('/'.join(name.split('/')[:2]), []).append(name)
    for file, names in web.items():
        try:
            results.update(run(tree, node, names, jobs))
        except Incomplete as error:
            results[file] = ('fail', str(error))
    return results


def not_started(tree, names, results):
    """Return the test files in these folders that have no result."""
    # The tests of one file can have a name each, below that of the file.
    known = set()
    for name in results:
        parts = name.split('/')
        known.update('/'.join(parts[:length]) for length in range(2, len(parts) + 1))
    files = {str(file.relative_to(tree / 'test').with_suffix(''))
             for name in names for file in (tree / 'test' / name).rglob('*.*js')
             # The names in the folder message are free, but the expected output is next to them.
             if (file.name.startswith('test') or file.with_suffix('.out').exists())
             and not {'fixtures', 'node_modules'} & set(file.parts)}
    return sorted(files - known)


def shorten(text, longest=1500):
    """Return the end of a long text, where the error is."""
    return text if len(text) <= longest else '…' + text[-longest:]


def forgive(results, known):
    """Mark the failures as flaky that have the known reason."""
    for name, reason in known.items():
        result, output = results.get(name, ('', ''))
        if result == 'fail' and reason in output:
            results[name] = ('flaky', output)


def compare(results, before):
    """Return the tests that fail although they passed in the last release."""
    return sorted(name for name, (result, _) in results.items()
                  if result == 'fail' and name in before)


def main():
    if sys.argv[1:2] == ['--compile']:
        build_native(pathlib.Path(sys.argv[2]), sys.argv[3:])
        return 0
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('name', help='what it runs on, such as Android')
    parser.add_argument('tree', type=pathlib.Path, help='the source of Node.js')
    parser.add_argument('node', help='the program to test')
    parser.add_argument('--passed', type=pathlib.Path, help='the tests that passed in the last release')
    parser.add_argument('--ordinary', help='a node for this computer, to see whose fault a failure is')
    parser.add_argument('--jobs', type=int, default=os.cpu_count())
    parser.add_argument('tests', nargs='*', help='run only these, such as parallel/test-fs-*')
    options = parser.parse_args()

    names, others = folders(options.tree)
    first_time = not (options.passed and options.passed.exists())
    before = set() if first_time else set(options.passed.read_text().split('\n')) - {''}
    not_ours = []
    try:
        results = run_all(options.tree, options.node, options.tests or names, options.jobs)
        if not results:
            raise Incomplete('None of them ran')
        known = KNOWN.get(options.name, {})
        forgive(results, known)
        # Some tests fail when the computer is busy, so nothing else runs next to them now.
        for _ in range(2):
            again = compare(results, before)
            if again:
                print(f'Trying {len(again)} tests again', flush=True)
                results.update({name: result for name, result in run_all(
                    options.tree, options.node, again, 1).items() if name in again})
                forgive(results, known)
        worse = compare(results, before)
        if worse and options.ordinary:
            print(f'Trying {len(worse)} tests on ordinary Node.js', flush=True)
            control = run_all(options.tree, options.ordinary, worse, 1)
            not_ours = [name for name in worse if control.get(name, ('',))[0] == 'fail']
            worse = [name for name in worse if name not in not_ours]
    except Incomplete as error:
        print(annotation(f'{options.name}: tests of Node.js', str(error)))
        return 1

    count = {kind: sum(1 for result, _ in results.values() if result == kind)
             for kind in ('ok', 'fail', 'flaky', 'skip')}
    failed = sorted(name for name, (result, _) in results.items() if result == 'fail')
    broken = first_time and not options.tests and count['fail'] * 3 > count['ok'] + count['fail']
    lines = [f'## {"❌" if worse or broken else "✅"} {options.name}: the tests of Node.js itself', '',
             f'{len(results)} tests: {count["ok"]} passed, {count["fail"]} cannot pass or failed, '
             f'{count["flaky"]} failed that are known to be unreliable, {count["skip"]} skipped themselves.']
    if broken:
        lines += ['', 'More than a third failed. That is too much to be the limits of a phone, so '
                  'something is broken: the library or the way the tests are started.']
    elif first_time and not options.tests:
        lines += ['', 'This is the first run, so there is nothing to compare with. '
                  'From the next release on, the tests that passed now have to pass again.']
    for name in worse:
        lines += ['', f'### {name}', '', 'It passed in the last release.', '',
                  '````', shorten(results[name][1]), '````']
    for title, some in [('These also fail on ordinary Node.js, so they do not count', not_ours),
                        ('New tests that fail', [] if first_time else
                         [name for name in failed if name not in before]),
                        ('Tests that are known to be unreliable and failed',
                         sorted(name for name, (result, _) in results.items() if result == 'flaky')),
                        ('Tests that passed in the last release and skip themselves now',
                         sorted(name for name in before if results.get(name, ('',))[0] == 'skip')),
                        ('Tests that tools/test.py does not start here', [] if options.tests else
                         not_started(options.tree, names, results)),
                        ('All tests that did not pass', failed)]:
        if some:
            lines += ['', f'<details><summary>{title} ({len(some)})</summary>', '',
                      *(f'- `{name}`' for name in some), '', '</details>']
    if not options.tests:
        lines += ['', '<details><summary>Folders that are left out</summary>', '',
                  *(f'- `{name}` ({number} files): these {LEFT_OUT[name]}'
                    for name, number in others.items()), '', '</details>']
        out = ROOT / 'build/test-results'
        out.mkdir(parents=True, exist_ok=True)
        (out / f'passed-{options.name.lower()}.txt').write_text(
            ''.join(f'{name}\n' for name in sorted(results) if results[name][0] == 'ok'))
        (out / f'failed-{options.name.lower()}.txt').write_text(
            '\n'.join(f'===== {name}\n{shorten(results[name][1], 4000)}\n' for name in failed))
    text = '\n'.join(lines) + '\n'
    print('\n' + re.sub(r'</?(details|summary)>', '', text))
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        if broken:
            print(annotation(f'{options.name}: tests of Node.js', f'{len(failed)} of them failed'))
        for name in worse:
            print(annotation(f'{options.name}: {name}', shorten(results[name][1])))
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as file:
            file.write(text)
    return 1 if worse or broken else 0


if __name__ == '__main__':
    sys.exit(main())
