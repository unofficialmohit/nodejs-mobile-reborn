"""Tests for the tools that decide what to release, and for the one that reports test results."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
from xml.etree import ElementTree

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOLS = ROOT / 'tools/release'


def load(name, folder=TOOLS):
    spec = importlib.util.spec_from_file_location(name, folder / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NewestLts(unittest.TestCase):
    def newest(self, *releases):
        return load('find-lts').newest_lts([{'version': v, 'lts': l} for v, l in releases])

    def test_highest_version_not_first_listed(self):
        self.assertEqual(self.newest(('v26.9.0', 'Lithium'), ('v26.15.1', 'Lithium')), 'v26.15.1')

    def test_ignores_versions_that_are_not_lts(self):
        self.assertEqual(self.newest(('v27.3.0', False), ('v26.15.1', 'Lithium')), 'v26.15.1')

    def test_ignores_maintenance_of_an_older_line(self):
        self.assertEqual(self.newest(('v24.30.0', 'Krypton'), ('v26.15.1', 'Lithium')), 'v26.15.1')

    def test_moves_to_a_new_line(self):
        self.assertEqual(self.newest(('v26.20.0', 'Lithium'), ('v27.6.0', 'Next')), 'v27.6.0')

    def test_no_lts_is_an_error(self):
        with self.assertRaises(ValueError):
            self.newest(('v27.0.0', False))


class Check(unittest.TestCase):
    def check(self, base, *extra):
        out = subprocess.run(
            [sys.executable, TOOLS / 'find-lts.py', 'check', '--base', base,
             '--skip-tag-check', *extra], capture_output=True, text=True)
        return out.returncode, dict(l.split('=', 1) for l in out.stdout.splitlines())

    def index(self, *versions):
        file = tempfile.NamedTemporaryFile('w', suffix='.json')
        self.addCleanup(file.close)
        entries = ', '.join(f'{{"version": "{v}", "lts": "Lithium"}}' for v in versions)
        file.write(f'[{entries}]')
        file.flush()
        return file.name

    def test_new_version(self):
        code, out = self.check('v26.15.1', '--index', self.index('v26.16.0', 'v26.15.1'))
        self.assertEqual((code, out['latest'], out['update']), (0, 'v26.16.0', 'true'))

    def test_same_version(self):
        self.assertEqual(self.check('v26.15.1', '--index', self.index('v26.15.1'))[1]['update'], 'false')

    def test_schedule_never_goes_back(self):
        self.assertEqual(self.check('v26.15.1', '--index', self.index('v26.14.0'))[1]['update'], 'false')

    def test_chosen_version_may_go_back(self):
        self.assertEqual(self.check('v26.15.1', '--node', 'v26.14.0')[1]['update'], 'true')

    def test_rejects_anything_but_a_release_tag(self):
        self.assertNotEqual(self.check('v26.15.1', '--node', 'main; rm -rf /')[0], 0)


class BumpVersion(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        header = self.root / 'engine/additions/src/mobile/version.h'
        header.parent.mkdir(parents=True)
        shutil.copy(ROOT / 'engine/additions/src/mobile/version.h', header)
        (self.root / 'VERSION').write_text('1.4.2\n')
        (self.root / 'engine/node-version.txt').write_text('v26.15.1\n')
        (self.root / 'CHANGELOG.md').write_text('# Changelog\n\nIntro.\n\n## 1.4.2\n\n- Old.\n')

    def bump(self, *args):
        return subprocess.run([sys.executable, TOOLS / 'bump-version.py', *args,
                               '--root', self.root], capture_output=True, text=True, check=True
                              ).stdout.strip()

    def read(self, name):
        return (self.root / name).read_text()

    def test_node_update_raises_minor_everywhere(self):
        self.assertEqual(self.bump('minor', '--node', 'v26.16.0'), '1.5.0')
        self.assertEqual(self.read('VERSION'), '1.5.0\n')
        self.assertEqual(self.read('engine/node-version.txt'), 'v26.16.0\n')
        header = self.read('engine/additions/src/mobile/version.h')
        for line in ('MAJOR_VERSION 1', 'MINOR_VERSION 5', 'PATCH_VERSION 0'):
            self.assertIn(f'#define NODE_MOBILE_{line}\n', header)
        changelog = self.read('CHANGELOG.md')
        self.assertIn('- Node.js v26.16.0 instead of v26.15.1. See', changelog)
        self.assertIn('/CHANGELOG_V26.md#26.16.0)', changelog)
        self.assertLess(changelog.index('## 1.5.0'), changelog.index('## 1.4.2'))
        self.assertLess(changelog.index('Intro.'), changelog.index('## 1.5.0'))

    def test_published_versions_are_never_reused(self):
        self.assertEqual(self.bump('minor', '--taken', '1.4.2', '1.5.0', 'v1.6.0'), '1.7.0')

    def test_patch_and_major(self):
        self.assertEqual(self.bump('patch'), '1.4.3')
        self.assertIn('/compare/1.4.2...1.4.3)', self.read('CHANGELOG.md'))
        self.assertEqual(self.bump('major'), '2.0.0')


class Repository(unittest.TestCase):
    def test_the_version_is_the_same_everywhere(self):
        version = (ROOT / 'VERSION').read_text().strip()
        major, minor, patch = version.split('.')
        header = (ROOT / 'engine/additions/src/mobile/version.h').read_text()
        self.assertIn(f'#define NODE_MOBILE_MAJOR_VERSION {major}\n', header)
        self.assertIn(f'#define NODE_MOBILE_MINOR_VERSION {minor}\n', header)
        self.assertIn(f'#define NODE_MOBILE_PATCH_VERSION {patch}\n', header)
        notes = subprocess.run([sys.executable, TOOLS / 'write-notes.py'],
                               capture_output=True, text=True, check=True).stdout
        maven = load('publish-maven')
        self.assertIn(f'implementation("{maven.GROUP}:{maven.NAME}:{version}")', notes)
        self.assertIn(f'implementation("{maven.GROUP}:{maven.NAME}:', (ROOT / 'README.md').read_text())


class Report(unittest.TestCase):
    BEGIN = {'step': 'begin', 'node': 'v26.15.1', 'platform': 'android x64'}
    END = {'step': 'end'}
    ERROR = ('Error: 100% wrong\n'
             '    at sum (/data/user/0/app/files/nodejs-project/tests/data.js:12:5)\n'
             '    at run (/data/user/0/app/files/nodejs-project/run.js:46:12)')

    @staticmethod
    def one(step, name, **more):
        about = {'area': 'data', 'name': name}
        return [{'step': 'start', **about}, {'step': step, **about, **more}]

    def report(self, *steps, before=''):
        with tempfile.TemporaryDirectory() as folder:
            page = pathlib.Path(folder, 'page.md')
            out = subprocess.run(
                [sys.executable, ROOT / 'tests/report.py', 'Android', '-'], cwd=ROOT,
                input=''.join(f'{before}{json.dumps(step)}\nother output\n' for step in steps),
                env={**os.environ, 'GITHUB_ACTIONS': 'true', 'GITHUB_STEP_SUMMARY': str(page)},
                capture_output=True, text=True)
            self.assertEqual(out.stderr, '')
            errors = [line for line in out.stdout.splitlines() if line.startswith('::error')]
            return out.returncode, errors, page.read_text()

    def test_everything_passed(self):
        code, errors, page = self.report(
            self.BEGIN, *self.one('pass', 'a', ms=1), *self.one('skip', 'b', reason='x'), self.END,
            before='12-28 10:11:12.131  4021  4021 I node-test: ')
        self.assertEqual((code, errors), (0, []))
        self.assertIn('all tests passed', page)
        self.assertIn('1 passed, 0 failed, 1 skipped. Node.js v26.15.1, android x64', page)

    def test_a_failure_is_marked_at_its_line(self):
        code, errors, page = self.report(
            self.BEGIN, *self.one('fail', 'a, b', ms=1, error=self.ERROR),
            *self.one('pass', 'c', ms=1), self.END)
        self.assertEqual(code, 1)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith(
            '::error file=tests/on-device/nodejs-project/tests/data.js,line=12,'
            'title=Android%3A data%3A a%2C b::Error: 100%25 wrong%0A    at sum'), errors[0])
        self.assertIn('1 passed, 1 failed', page)
        self.assertIn(self.ERROR, page)

    def test_a_crash_names_the_test_that_was_running(self):
        code, errors, _ = self.report(
            self.BEGIN, *self.one('pass', 'a', ms=1), *self.one('pass', 'EventEmitter')[:1])
        self.assertEqual((code, len(errors)), (1, 1))
        self.assertRegex(errors[0], r'tests/data\.js,line=\d+,title=Android%3A data%3A EventEmitter'
                                    '::Node.js crashed, hung or stopped during')

    def test_stopping_between_two_tests_is_a_failure(self):
        code, errors, _ = self.report(self.BEGIN, *self.one('pass', 'a', ms=1))
        self.assertEqual((code, len(errors)), (1, 1))
        self.assertIn('stopped after this test', errors[0])

    def test_no_test_at_all_is_a_failure(self):
        for steps in [], [self.BEGIN], [self.BEGIN, self.END]:
            code, errors, page = self.report(*steps)
            self.assertEqual((code, len(errors)), (1, 1))
            self.assertIn('No test ran', page)

    def test_only_the_last_run_in_a_log_counts(self):
        code, _, _ = self.report(
            self.BEGIN, *self.one('fail', 'a', error='x'), self.END,
            self.BEGIN, *self.one('pass', 'a', ms=1), self.END)
        self.assertEqual(code, 0)


@unittest.skipUnless(shutil.which('ruby'), 'needs Ruby')
class Podspec(unittest.TestCase):
    """The podspec has to offer the same download as Package.swift."""
    # As much of CocoaPods as the file uses.
    READ = '''
require 'json'
values = {}
spec = Object.new
spec.define_singleton_method(:method_missing) do |name, *given|
  name.end_with?('=') ? values[name.to_s.chomp('=')] = given.size > 1 ? given : given[0] : values[name.to_s]
end
module Pod; module Spec; end; end
Pod::Spec.define_singleton_method(:new) { |&block| block.call(spec) }
load ARGV[0]
puts JSON.generate(values)
'''

    def podspec(self, *download):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for file in ('Package.swift', 'VERSION', 'nodejs-mobile-reborn.podspec',
                         'tools/release/set-swift-download.py'):
                (root / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / file, root / file)
            subprocess.run([sys.executable, root / 'tools/release/set-swift-download.py', *download],
                           check=True)
            out = subprocess.run(['ruby', '-e', self.READ, root / 'nodejs-mobile-reborn.podspec'],
                                 capture_output=True, text=True, check=True)
            return json.loads(out.stdout)

    def test_a_release_downloads_what_the_swift_package_does(self):
        spec = self.podspec('https://example.com/a.zip', 'ab' * 32)
        self.assertIn("'https://example.com/a.zip'", spec['prepare_command'])
        self.assertIn(f"'{'ab' * 32}  NodeMobile.zip'", spec['prepare_command'])
        self.assertEqual(spec['source']['tag'], (ROOT / 'VERSION').read_text().strip())

    def test_a_local_build_downloads_nothing(self):
        self.assertNotIn('prepare_command', self.podspec('local'))

    def test_both_have_the_same_oldest_ios_and_module(self):
        spec = self.podspec('local')
        package = (ROOT / 'Package.swift').read_text()
        self.assertIn(f'.iOS("{spec["platform"][1]}")', package)
        self.assertIn(f'.library(name: "{spec["module_name"]}"', package)


class Official(unittest.TestCase):
    """tests/official/run.py, with a stand-in for the test program of Node.js.

    The stand-in reads what each test does on each try from a file, where P is a
    pass, F a failure, U a failure of a test known to be unreliable, S a skip, X the
    end of the program and K a failure with the error in KNOWN. It writes down which tests it was asked for.
    """
    PROGRAM = '''
import json, pathlib, sys
node = sys.argv[sys.argv.index('--shell') + 1]
names = sys.argv[sys.argv.index('-j') + 2:]
state = pathlib.Path('state.json'); data = json.loads(state.read_text())
todo = [(name, tries) for name, tries in sorted(data[node].items())
        if any((name + '/').startswith(asked + '/') for asked in names)]
if not todo: sys.exit(print('No tests to run.') or 1)
print(f'TAP version 13\\n1..{len(todo)}')
for number, (name, tries) in enumerate(todo, 1):
    now, data[node][name] = tries[0], tries[1:] or tries
    if now == 'X': sys.exit('no answer')
    print('not ok' if now in 'FUK' else 'ok', number,
          name + {'S': ' # skip why', 'U': ' # TODO : Fix flaky test'}.get(now, ''))
    print('  ---\\n  duration_ms: 1.0')
    if now == 'F': print('  severity: fail\\n  exitcode: 1\\n  stack: |-\\n    Error: broken\\n        at x.js:1')
    if now == 'K': print('  severity: fail\\n  exitcode: 1\\n  stack: |-\\n    Error: not equal:\\n    143 !== null')
    print('  ...')
data['asked'].append([node, names]); state.write_text(json.dumps(data))
'''

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        (self.root / 'tests/official').mkdir(parents=True)
        for file in 'tests/report.py', 'tests/official/run.py':
            shutil.copy(ROOT / file, self.root / file)
        self.tree = self.root / 'tree'
        for name in ('parallel/testcfg.py', 'wpt/testcfg.py', 'wpt/test-url.js', 'wpt/test-file.js',
                     'addons/test-one.js', 'fixtures/test-data.js'):
            (self.tree / 'test' / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / 'test' / name).touch()
        (self.tree / 'tools').mkdir()
        (self.tree / 'tools/test.py').write_text(self.PROGRAM)

    def official(self, phone, before=None, computer=None):
        state = self.tree / 'state.json'
        state.write_text(json.dumps({'phone': phone, 'computer': computer or {}, 'asked': []}))
        passed = self.root / 'passed.txt'
        if before is not None:
            passed.write_text(''.join(f'{name}\n' for name in before))
        out = subprocess.run(
            [sys.executable, self.root / 'tests/official/run.py', 'Android', self.tree, 'phone',
             '--passed', passed, '--ordinary', 'computer'], capture_output=True, text=True,
            env={**os.environ, 'GITHUB_ACTIONS': 'true',
                 'GITHUB_STEP_SUMMARY': str(self.root / 'page.md')})
        self.assertEqual(out.stderr, '')
        self.asked = json.loads(state.read_text())['asked']
        results = self.root / 'build/test-results/passed-android.txt'
        self.passed = results.read_text().split() if results.exists() else None
        return out.returncode, [line for line in out.stdout.split('\n') if line.startswith('::error')]

    OKAY = {'wpt/test-url/one': 'P', 'wpt/test-file/one': 'P'}

    def test_the_first_time_only_makes_the_list(self):
        self.assertEqual(self.official({**self.OKAY, 'parallel/a': 'P', 'parallel/b': 'F', 'parallel/c': 'S',
                                        'parallel/d': 'U'}), (0, []))
        self.assertEqual(self.passed, ['parallel/a', 'wpt/test-file/one', 'wpt/test-url/one'])
        page = (self.root / 'page.md').read_text()
        self.assertIn('6 tests: 3 passed, 1 cannot pass or failed, 1 failed that are known to be '
                      'unreliable, 1 skipped themselves.', page)
        self.assertIn('known to be unreliable and failed (1)</summary>\n\n- `parallel/d`\n', page)

    def test_the_first_time_can_be_too_bad(self):
        code, errors = self.official({'parallel/a': 'P', 'parallel/b': 'F'})
        self.assertEqual((code, len(errors)), (1, 1))

    def test_an_early_end_is_an_error(self):
        code, errors = self.official({'parallel/a': 'P', 'parallel/b': 'X'}, ['parallel/a', 'parallel/b'])
        self.assertEqual((code, len(errors)), (1, 1))
        self.assertIn('stopped after 1 of 2 tests:%0Ano answer', errors[0])

    def test_one_file_of_wpt_that_gives_no_answer(self):
        code, errors = self.official({'parallel/a': 'P', 'wpt/test-file/one': 'X', 'wpt/test-url/one': 'P'})
        self.assertEqual((code, errors), (0, []))
        self.assertEqual(self.passed, ['parallel/a', 'wpt/test-url/one'])

    def test_files_that_were_not_started_are_listed(self):
        for name in 'test-a.js', 'test-lost.mjs', 'helper.js':
            (self.tree / 'test/parallel' / name).touch()
        self.official({**self.OKAY, 'parallel/test-a': 'P'})
        page = (self.root / 'page.md').read_text()
        self.assertIn('does not start here (1)</summary>\n\n- `parallel/test-lost`\n', page)

    def test_a_test_that_passed_before_must_pass_again(self):
        code, errors = self.official(
            {'parallel/a': 'F', 'parallel/b': 'F'}, ['parallel/a'], {'parallel/a': 'P'})
        self.assertEqual((code, len(errors)), (1, 1))
        self.assertTrue(errors[0].startswith('::error title=Android%3A parallel/a::Error: broken'), errors)

    def test_a_failure_gets_more_tries(self):
        self.assertEqual(self.official({'parallel/a': 'FFP'}, ['parallel/a']), (0, []))
        self.assertEqual(self.passed, ['parallel/a'])
        self.assertEqual([names for _, names in self.asked], [['parallel']] + [['parallel/a']] * 2)

    LUCK = 'parallel/test-child-process-exec-timeout-expire'

    def test_a_known_failure_does_not_stop_a_release(self):
        self.assertEqual(self.official({'parallel/a': 'P', self.LUCK: 'K'}, ['parallel/a', self.LUCK]), (0, []))
        self.assertEqual(self.passed, ['parallel/a'])
        self.assertEqual(self.official({self.LUCK: 'FK'}, [self.LUCK]), (0, []))

    def test_another_failure_of_the_same_test_does(self):
        code, errors = self.official({self.LUCK: 'F'}, [self.LUCK], {self.LUCK: 'P'})
        self.assertEqual((code, len(errors)), (1, 1))

    def test_the_known_failure_of_another_test_does(self):
        code, errors = self.official({'parallel/a': 'K'}, ['parallel/a'], {'parallel/a': 'P'})
        self.assertEqual((code, len(errors)), (1, 1))

    def test_a_failure_of_ordinary_node_does_not_count(self):
        self.assertEqual(self.official({'parallel/a': 'F'}, ['parallel/a'], {'parallel/a': 'F'}), (0, []))

    def test_a_new_test_that_fails_does_not_stop_a_release(self):
        self.assertEqual(self.official({'parallel/a': 'P', 'parallel/new': 'F'}, ['parallel/a']), (0, []))
        self.assertIn('New tests that fail (1)', (self.root / 'page.md').read_text())

    def test_nothing_ran(self):
        code, errors = self.official({}, ['parallel/a'])
        self.assertEqual((code, len(errors)), (1, 1))

    def test_a_folder_that_nobody_decided_about_is_an_error(self):
        (self.tree / 'test/brand-new').mkdir()
        out = subprocess.run([sys.executable, self.root / 'tests/official/run.py', 'Android', self.tree,
                              'phone'], capture_output=True, text=True)
        self.assertEqual(out.returncode, 1)
        self.assertIn('test/brand-new is new', out.stderr)



class GitHub:
    """Stands in for GitHub and for the clock, so that hours pass at once.

    What happens to each try is given: none (no Mac), works, fails, stopped (by a
    person), or endless.
    """
    MINUTES = {'none': 15, 'works': 40, 'fails': 40, 'stopped': 10, 'endless': 10000}

    def __init__(self, tool, tries):
        self.tool, self.tries = tool, list(tries)
        self.now = 0
        self.runs = {}  # number: [title, [(when, what) for each try]]
        self.requests = []
        self.silent = lambda: False  # whether it is out of order
        self.says_which = True  # whether it says the number of a new run

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def begin(self, title, what=None):
        self.runs[100 + len(self.runs)] = [title, [(self.now, what or self.tries.pop(0))]]
        return max(self.runs)

    def ask(self, path, send=None):
        if self.silent():
            raise self.tool.NoAnswer('HTTP 502')
        path = path.split('?')[0]
        if send is not None:
            self.requests.append(path)
        if path == 'actions/workflows/mac.yml/runs':
            # A new run is not in the list at once.
            return {'workflow_runs': [{'id': run, 'display_title': title} for run, (title, tries) in self.runs.items()
                                      if self.now - tries[0][0] > 90]}
        if path == 'actions/workflows/mac.yml/dispatches':
            run = self.begin(send['inputs']['title'])
            return {'workflow_run_id': run} if self.says_which and send.get('return_run_details') else {}
        if path.startswith('check-runs/'):
            return [{'path': '.github', 'start_line': 1, 'annotation_level': 'failure', 'title': '',
                     'message': 'Process completed with exit code 1.'},
                    {'path': 'tests/x.js', 'start_line': 7, 'annotation_level': 'failure', 'title': 'iOS: x',
                     'message': 'It is not y'}]
        run = int(path.split('/')[2])
        tries = self.runs[run][1]
        when, what = tries[-1]
        minutes = (self.now - when) / 60
        over = minutes >= self.MINUTES[what]
        if path.endswith('/rerun-failed-jobs'):
            if not over:
                raise self.tool.NoAnswer('This workflow is already running (HTTP 403)')
            tries.append((self.now, self.tries.pop(0)))
            return {}
        if path.endswith('/jobs'):
            mac = what != 'none' and minutes > 5
            return {'jobs': [{'id': 1, 'name': 'Build', 'runner_id': 7 if mac else 0},
                             {'id': 2, 'name': 'Something else', 'runner_id': None}]}
        return {'run_attempt': len(tries), 'status': 'completed' if over else 'queued' if minutes < 5 else 'in_progress',
                'conclusion': {'works': 'success', 'stopped': 'cancelled'}.get(what, 'failure') if over else None}


class RunOnMac(unittest.TestCase):
    def github(self, *tries):
        self.tool = load('run-on-mac')
        github = GitHub(self.tool, tries)
        self.tool.ask = github.ask
        return github

    def watch(self, github, job='library'):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run, result = self.tool.watch(job, 'A title', 'a' * 40, 'https://example.org/', clock=github)
        self.out = out.getvalue()
        return run, result

    def started(self, github):
        return sum(1 for path in github.requests if path.endswith('dispatches'))

    def test_a_mac_at_once(self):
        github = self.github('works')
        self.assertEqual(self.watch(github), (100, 'done'))
        self.assertEqual(self.out.splitlines(), [
            'This happens on a Mac: https://example.org/100', 'Try 1: waiting for a Mac',
            'Try 1: a Mac is working on it', 'Try 1: done'])

    def test_it_asks_until_there_is_a_mac(self):
        github = self.github(*['none'] * 9, 'works')
        self.assertEqual(self.watch(github), (100, 'done'))
        self.assertEqual((self.started(github), len(github.requests)), (1, 10))
        self.assertLess(github.now, (9 * 17 + 45) * 60, 'it lost time between the tries')

    def test_a_failure_gets_one_more_try(self):
        # In a new run, because a run that is repeated has the old mac.yml.
        github = self.github('fails', 'works')
        self.assertEqual(self.watch(github), (101, 'done'))
        self.assertLess(github.now, 85 * 60, 'it lost time between the tries')

    def test_it_fails_after_two_failures_and_says_why(self):
        github = self.github('none', 'fails', 'none', 'none', 'fails')
        self.assertEqual(self.watch(github), (101, 'failed'))
        self.assertIn('::error file=tests/x.js,line=7,title=iOS%3A x::It is not y', self.out)
        self.assertNotIn('Process completed', self.out)

    def test_a_person_can_stop_it(self):
        self.assertEqual(self.watch(self.github('none', 'stopped')), (100, 'failed'))

    def test_it_goes_on_with_a_run_from_before(self):
        # The number of the run that does it: the one from before, or a new one.
        for before, tries, expected in (('works', [], 100), ('none', ['works'], 100),
                                        ('fails', ['works'], 102), ('stopped', ['works'], 102)):
            for minutes in (2, 60):
                # The try from before has just begun, or it is over.
                if minutes == 2 and before in ('fails', 'stopped'):
                    continue
                with self.subTest(before=before, minutes=minutes):
                    github = self.github(*tries)
                    github.begin('A title', before)
                    github.begin('Another title', 'endless')
                    github.sleep(minutes * 60)
                    self.assertEqual(self.watch(github), (expected, 'done'))

    def test_a_failure_from_before_does_not_count(self):
        github = self.github('fails', 'works')
        github.begin('A title', 'fails')
        github.sleep(3600)
        self.assertEqual(self.watch(github), (102, 'done'))

    def test_a_build_that_is_gone_is_made_again(self):
        github = self.github('works')
        github.begin('A title', 'works')
        github.sleep(3600)
        self.assertEqual(self.watch(github, 'device'), (101, 'done'))

    def test_github_can_be_out_of_order(self):
        # For an hour, and that three times.
        github = self.github(*['none'] * 4, 'works')
        github.silent = lambda: github.now % 5400 > 1800
        self.assertEqual(self.watch(github), (100, 'done'))
        github = self.github()
        github.silent = lambda: True
        with self.assertRaises(self.tool.Failed):
            self.watch(github)
        self.assertLess(github.now, 2 * 3600)

    def test_github_does_not_say_which_run_it_started(self):
        github = self.github('none', 'fails', 'works')
        github.says_which = False
        self.assertEqual(self.watch(github), (101, 'done'))
        self.assertEqual(self.started(github), 2)

    def test_it_gives_up_before_github_stops_it(self):
        for tries in (['endless'], ['none'] * 30):
            github = self.github(*tries)
            self.assertEqual(self.watch(github), (100, 'waiting'))
            self.assertLess(github.now, 345 * 60)

    def test_no_run_has_more_tries_than_github_allows(self):
        github = self.github(*['none'] * 3, 'works')
        self.tool.MOST_ATTEMPTS = 3
        self.assertEqual(self.watch(github), (101, 'done'))

    def test_the_workflows_use_the_same_names(self):
        workflows = ROOT / '.github/workflows'
        mac, build = ((workflows / f'{name}.yml').read_text() for name in ('mac', 'build-and-test'))
        names = list(load('run-on-mac').NAMES)
        self.assertEqual(re.search(r'options: \[(.*)\]', mac)[1].split(', '), names)
        self.assertEqual(set(re.findall(r"inputs\.job == '([\w-]+)'", mac)), set(names))
        for artifact in ('release-ios', 'test-results-ios', 'official-tests-ios'):
            self.assertIn(f'name: {artifact}\n', mac)
            self.assertIn(artifact, build)
        # retry-release.py recognizes these steps.
        steps = re.findall(r'- name: (.*)\n(?:        .*\n)*?        run: tools/release/run-on-mac.py', build)
        self.assertEqual(len(steps), build.count('run: tools/release/run-on-mac.py'))
        for step in steps:
            self.assertTrue(step.endswith(' on a Mac'), step)
        self.assertEqual(build.count('- name: Continue later\n'), len(steps))



class RetryRelease(unittest.TestCase):
    # As GitHub describes them.
    WORKED = {'conclusion': 'success', 'runner_id': 7}
    SKIPPED = {'conclusion': 'skipped', 'runner_id': None}
    RUNNING = {'conclusion': None, 'runner_id': 7}
    NO_MACHINE = {'conclusion': 'cancelled', 'runner_id': 0}
    STOPPED = {'conclusion': 'cancelled', 'runner_id': 7, 'step': 'Build'}
    FAILED = {'conclusion': 'failure', 'runner_id': 7, 'step': 'Install the NDK'}
    NO_MAC_YET = {'conclusion': 'failure', 'runner_id': 7, 'step': 'Continue later'}
    FAILED_ON_MAC = {'conclusion': 'failure', 'runner_id': 7, 'step': 'Test on a Mac'}

    def goes_on(self, *attempts, number=None):
        """Return whether it goes on after these attempts, each a list of what happened to its jobs."""
        tool = load('retry-release')
        number = number or len(attempts)
        sent = []

        def ask(path, send=None):
            if send is not None:
                sent.append((path, send))
                return {}
            attempt = attempts[int(path.split('/')[4]) - number - 1]
            return {'jobs': [{'name': f'Job {n}', 'conclusion': job['conclusion'], 'runner_id': job['runner_id'],
                              'steps': [{'name': 'Set up job', 'conclusion': 'success'},
                                        {'name': job['step'], 'conclusion': job['conclusion']}] if 'step' in job else []}
                             for n, job in enumerate(attempt)]}

        tool.ask = ask
        with tempfile.NamedTemporaryFile('r') as output, contextlib.redirect_stdout(io.StringIO()), \
                unittest.mock.patch.dict(os.environ, {'GITHUB_RUN_ID': '42', 'GITHUB_RUN_ATTEMPT': str(number),
                                                      'GITHUB_OUTPUT': output.name}):
            tool.main()
            again = output.read()
        self.assertEqual((again, sent), ('again=true\n', [
            ('actions/workflows/retry.yml/dispatches', {'ref': 'main', 'inputs': {'run': '42'}})]) if sent else ('', []))
        return bool(sent)

    def test_a_missing_machine_is_no_failure(self):
        for missing in (self.NO_MACHINE, self.NO_MAC_YET):
            attempt = [self.WORKED, missing, self.SKIPPED, self.RUNNING]
            self.assertTrue(self.goes_on(attempt))
            self.assertTrue(self.goes_on(attempt, attempt, attempt))
            self.assertTrue(self.goes_on(attempt, attempt, number=9))
            self.assertFalse(self.goes_on(attempt, attempt, number=10))

    def test_a_job_may_fail_once(self):
        self.assertTrue(self.goes_on([self.FAILED, self.WORKED]))
        self.assertFalse(self.goes_on([self.FAILED, self.WORKED], [self.FAILED, self.WORKED]))
        self.assertTrue(self.goes_on([self.FAILED, self.NO_MAC_YET], [self.WORKED, self.FAILED]))
        self.assertFalse(self.goes_on([self.FAILED, self.NO_MACHINE], [self.FAILED, self.NO_MACHINE]))

    def test_a_job_on_a_mac_had_its_second_try(self):
        self.assertFalse(self.goes_on([self.FAILED_ON_MAC, self.NO_MACHINE]))

    def test_what_a_person_stopped_stays_stopped(self):
        self.assertFalse(self.goes_on([self.STOPPED, self.NO_MACHINE, self.WORKED]))


class PublishMaven(unittest.TestCase):
    FILES = ('.aar', '.pom', '-sources.jar', '-javadoc.jar')

    def setUp(self):
        self.tool = load('publish-maven')
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        (self.folder / 'nodejs-mobile-reborn-1.4.0.aar').write_bytes(b'the library')
        (self.folder / 'THIRD-PARTY-LICENSES.txt').write_text('Many')
        self.sent = []

    def publish(self, *answers, published=(False,), version='1.4.0'):
        """Publish while Maven Central gives these answers. Return (what it printed, the error)."""
        answers, published = list(answers), list(published)

        def ask(path, *options, longest=60, **query):
            if path == 'published':
                self.assertEqual(query, {'namespace': 'io.github.unofficialmohit', 'name': 'nodejs-mobile-reborn',
                                         'version': version})
                return json.dumps({'published': published.pop(0)})
            if path == 'upload':
                self.sent.append(query)
                with zipfile.ZipFile(options[1].removeprefix('bundle=@')) as bundle:
                    self.bundle = {name: bundle.read(name) for name in bundle.namelist()}
                return 'number-1\n'
            self.assertEqual((path, query), ('status', {'id': 'number-1'}))
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer if isinstance(answer, dict) else {'deploymentState': answer})

        def sign(files):
            for file in files:
                file.with_name(f'{file.name}.asc').write_text(f'signed {file.name}')

        self.tool.ask, self.tool.sign = ask, sign
        error, output = None, io.StringIO()
        with contextlib.redirect_stdout(output), unittest.mock.patch.object(self.tool.time, 'sleep'), \
                unittest.mock.patch.object(sys, 'argv', ['publish-maven.py', version, '--files', str(self.folder),
                                                         '--source', str(ROOT)]):
            try:
                self.tool.main()
            except SystemExit as end:
                error = str(end)
        return output.getvalue(), error

    def test_it_sends_everything_that_is_required(self):
        output, error = self.publish('PENDING', 'VALIDATING', 'PUBLISHING', 'PUBLISHED')
        self.assertIsNone(error)
        self.assertIn('Published io.github.unofficialmohit:nodejs-mobile-reborn:1.4.0', output)
        self.assertEqual(self.sent, [{'name': 'nodejs-mobile-reborn 1.4.0', 'publishingType': 'AUTOMATIC'}])
        start = 'io/github/unofficialmohit/nodejs-mobile-reborn/1.4.0/nodejs-mobile-reborn-1.4.0'
        self.assertEqual(sorted(self.bundle), sorted(
            start + file + extra for file in self.FILES for extra in ('', '.asc', '.md5', '.sha1')))
        self.assertEqual(self.bundle[start + '.aar'], b'the library')
        for file in self.FILES:
            for kind in ('md5', 'sha1'):
                self.assertEqual(self.bundle[f'{start}{file}.{kind}'].decode(),
                                 hashlib.new(kind, self.bundle[start + file]).hexdigest())
        with zipfile.ZipFile(io.BytesIO(self.bundle[start + '-sources.jar'])) as jar:
            self.assertEqual(jar.namelist(), ['nodejs/mobile/reborn/NodeRuntime.java', 'LICENSE',
                                              'THIRD-PARTY-LICENSES.txt'])

    def test_the_description_has_what_maven_central_asks_for(self):
        self.publish('PUBLISHED')
        pom = ElementTree.fromstring(next(self.bundle[name] for name in self.bundle if name.endswith('.pom')))
        space = {'': 'http://maven.apache.org/POM/4.0.0'}
        for path, text in {'groupId': 'io.github.unofficialmohit', 'artifactId': 'nodejs-mobile-reborn',
                           'version': '1.4.0', 'packaging': 'aar', 'scm/tag': '1.4.0'}.items():
            self.assertEqual(pom.findtext(path, namespaces=space), text)
        for path in ('name', 'description', 'url', 'licenses/license/name', 'licenses/license/url',
                     'developers/developer/name', 'scm/connection', 'scm/developerConnection', 'scm/url'):
            self.assertTrue(pom.findtext(path, namespaces=space), path)

    def test_a_published_version_is_left_alone(self):
        output, error = self.publish(published=[True])
        self.assertIsNone(error)
        self.assertIn('already on Maven Central', output)
        self.assertEqual(self.sent, [])

    def test_it_says_why_maven_central_refused_it(self):
        refused = {'deploymentState': 'FAILED', 'errors': {'the aar': ['Invalid signature']}}
        self.assertIn('Invalid signature', self.publish('VALIDATING', refused, published=[False, False])[1])

    def test_an_earlier_try_got_through(self):
        self.assertIsNone(self.publish({'deploymentState': 'FAILED'}, published=[False, True])[1])

    def test_maven_central_can_be_out_of_order(self):
        broken = self.tool.NoAnswer('curl: (22) The requested URL returned error: 503')
        self.assertIsNone(self.publish('VALIDATING', broken, broken, 'PUBLISHED')[1])
        self.assertIn('503', self.publish(broken)[1])

    def test_a_token_that_does_not_work_is_reported_at_once(self):
        output, error = self.publish(self.tool.NoAnswer('curl: (22) The requested URL returned error: 401'))
        self.assertIn('401', error)
        self.assertEqual(output.count('401'), 1)

    def test_copying_can_take_long(self):
        self.assertIsNone(self.publish('PUBLISHING')[1])
        self.assertIn('still VALIDATING', self.publish('VALIDATING')[1])

    def test_only_a_version_is_accepted(self):
        self.assertIn('is not a version', self.publish(version='v1.4.0')[1])


if __name__ == '__main__':
    unittest.main()
