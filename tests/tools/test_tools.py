"""Tests for the tools that decide what to release, and for the one that reports test results."""
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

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
        self.assertIn('Updates Node.js from v26.15.1 to v26.16.0.', changelog)
        self.assertLess(changelog.index('## 1.5.0'), changelog.index('## 1.4.2'))
        self.assertLess(changelog.index('Intro.'), changelog.index('## 1.5.0'))

    def test_published_versions_are_never_reused(self):
        self.assertEqual(self.bump('minor', '--taken', '1.4.2', '1.5.0', 'v1.6.0'), '1.7.0')

    def test_patch_and_major(self):
        self.assertEqual(self.bump('patch'), '1.4.3')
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
        self.assertIn(f':{version}@aar', notes)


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
            for file in ('Package.swift', 'VERSION', 'node-js-mobile-reborn.podspec',
                         'tools/release/set-swift-download.py'):
                (root / file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / file, root / file)
            subprocess.run([sys.executable, root / 'tools/release/set-swift-download.py', *download],
                           check=True)
            out = subprocess.run(['ruby', '-e', self.READ, root / 'node-js-mobile-reborn.podspec'],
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
    pass, F a failure, U a failure of a test known to be unreliable, S a skip and X
    the end of the program. It writes down which tests it was asked for.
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
    print('not ok' if now in 'FU' else 'ok', number,
          name + {'S': ' # skip why', 'U': ' # TODO : Fix flaky test'}.get(now, ''))
    print('  ---\\n  duration_ms: 1.0')
    if now == 'F': print('  severity: fail\\n  exitcode: 1\\n  stack: |-\\n    Error: broken\\n        at x.js:1')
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
        self.assertIn('6 tests: 3 passed, 1 cannot pass or failed, 1 failed that Node.js calls '
                      'unreliable, 1 skipped themselves.', (self.root / 'page.md').read_text())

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


if __name__ == '__main__':
    unittest.main()
