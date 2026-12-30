#!/usr/bin/env python3
"""Let a Mac at GitHub do a job, and ask again until there is one.

GitHub has had too few Macs since November 2026. It looks for one for 15 minutes,
then cancels the job, and no setting changes that. On some days this happens to
every second job. A job that waits for a Mac itself would end the whole release.

So the jobs for iOS in build-and-test.yml run on Linux and call this. It starts
mac.yml, which has the work itself, and watches it:

  - If there was no Mac, it asks again at once, as often as necessary.
  - If the job had a Mac and failed, it gets one more try, because a download or a
    simulator fails now and then. If it fails again, so does this.
  - If the same job was started before and still runs or got no Mac, this goes on
    with that. So a release can be stopped and repeated without losing a build.
  - A job on Linux has to end after 6 hours. Shortly before, this gives up with the
    output waiting=true, and release.yml continues the run later.

The files that the tests made on the Mac are in build/mac/ afterwards, with a
folder for each artifact. A build is not, it is in the cache.

Usage: tools/release/run-on-mac.py device|simulator|library|official-tests

Environment: GH_TOKEN, which may start workflows, and what GitHub sets in each job
"""
import datetime
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'tools/release')]
from github import NoAnswer, ask  # noqa: E402
from report import annotation  # noqa: E402

BUILDS = {'device': 'Node.js for iOS device', 'simulator': 'Node.js for iOS simulator'}
TESTS = {'library': 'iOS library', 'official-tests': 'Tests of Node.js itself on iOS'}
NAMES = {**BUILDS, **TESTS}
PAUSE = 60  # seconds between two looks
LONGEST = 340 * 60  # seconds until this gives up
MOST_ERRORS = 90  # in a row, so that an hour without answers is no failure
MOST_ATTEMPTS = 50  # of one run; GitHub allows no more
OLDEST = 20  # days; GitHub repeats nothing that is older than 30


class Failed(Exception):
    """Asking again does not help."""


def find(title):
    """Return the number of the newest run with this title, or None."""
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=OLDEST)
    runs = ask(f'actions/workflows/mac.yml/runs?per_page=100&created=%3E{since:%Y-%m-%d}')['workflow_runs']
    return max((run['id'] for run in runs if run['display_title'] == title), default=None)


def start(job, title, commit):
    """Start mac.yml, and return the number of the run if GitHub says it."""
    return ask('actions/workflows/mac.yml/dispatches', {
        'ref': 'main', 'inputs': {'job': job, 'title': title, 'commit': commit},
        'return_run_details': True}).get('workflow_run_id')


def look(run):
    """Return how a run is doing, and in which try."""
    state = ask(f'actions/runs/{run}')
    attempt = state['run_attempt']
    jobs = ask(f'actions/runs/{run}/attempts/{attempt}/jobs?per_page=100')['jobs']
    had_mac = any(job['runner_id'] for job in jobs)
    if state['status'] != 'completed':
        return ('working' if had_mac else 'waiting'), attempt
    if state['conclusion'] == 'failure' and jobs and not had_mac:
        return 'no Mac', attempt
    # Only when a person stopped it, GitHub calls the whole run "cancelled".
    return {'success': 'done', 'cancelled': 'stopped'}.get(state['conclusion'], 'failed'), attempt


def explain(run, attempt):
    """Show here what the failed job reported on its own page."""
    try:
        for job in ask(f'actions/runs/{run}/attempts/{attempt}/jobs?per_page=100')['jobs']:
            for note in ask(f'check-runs/{job["id"]}/annotations'):
                # This one of GitHub says no more than that it failed.
                if note['annotation_level'] == 'failure' and not note['message'].startswith('Process completed'):
                    where = () if note['path'] == '.github' else (note['path'], note['start_line'])
                    print(annotation(note['title'] or job['name'], note['message'], *where))
    except NoAnswer as error:
        print(f'GitHub: {error}')


def watch(job, title, commit, link, clock=time):
    """Return the number of the run, and whether the job is done, failed or neither yet."""
    end = clock.time() + LONGEST
    run = None
    asked = False  # whether this has started the run
    ours = False  # whether it has seen it at work. How a run ended before says nothing.
    over = set()  # runs that do not go on
    failures = errors = 0
    said = None

    def say(text):
        nonlocal said
        if text != said:
            print(text, flush=True)
        said = text

    while clock.time() < end:
        try:
            if run is None:
                last = find(title)
                if last is None or last in over:
                    last = None if asked else start(job, title, commit)
                    asked = True
                    if last is None:
                        raise NoAnswer('it did not say which run it has started')
                run, ours = last, asked
                print(f'This happens on a Mac: {link}{run}', flush=True)
            state, attempt = look(run)
            if state in ('waiting', 'working'):
                ours = True
                say(f'Try {attempt}: ' + ('a Mac is working on it' if state == 'working' else 'waiting for a Mac'))
            elif state == 'done' and (ours or job in TESTS):
                say(f'Try {attempt}: done')
                return run, 'done'
            elif state == 'no Mac' and attempt < MOST_ATTEMPTS:
                say(f'Try {attempt}: GitHub had no Mac, asking again')
                # GitHub refuses this while the run is still ending, or if it has
                # started again already. The next look shows which.
                ask(f'actions/runs/{run}/rerun-failed-jobs', {})
                ours = True
            else:
                # This run is of no more use. That is also true for a build that was
                # done before, because then the cache does not have it any more.
                if ours and state in ('failed', 'stopped'):
                    failures += 1
                    if state == 'stopped' or failures > 1:
                        explain(run, attempt)
                        return run, 'failed'
                    say(f'Try {attempt}: it failed on the Mac, once more')
                over.add(run)
                run, asked = None, False
                continue
            errors = 0
        except NoAnswer as error:
            errors += 1
            print(f'GitHub: {error}', flush=True)
            if errors == MOST_ERRORS:
                raise Failed(f'GitHub does not do it: {error}') from error
        clock.sleep(PAUSE)
    return run, 'waiting'


def fetch(run, tries=20):
    """Download what the Mac made, and show its summary on the page of this run."""
    folder = ROOT / 'build/mac'
    command = ['gh', 'run', 'download', str(run), '--repo', os.environ['GITHUB_REPOSITORY'], '--dir', str(folder)]
    while subprocess.run(command).returncode:
        tries -= 1
        if not tries:
            raise Failed('The files from the Mac cannot be downloaded')
        time.sleep(30)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as page:
        for file in sorted(folder.glob('*/summary.md')):
            page.write(file.read_text(encoding='utf-8') + '\n')


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in NAMES:
        sys.exit(__doc__)
    job = sys.argv[1]
    commit = subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], text=True).strip()
    if job in BUILDS:
        # The same source always gives the same build, whoever asked for it.
        of = f'source {(ROOT / "engine/source-hash.txt").read_text()[:10]}'
    else:
        of = f'commit {commit[:10]}, for run {os.environ["GITHUB_RUN_ID"]}'
    title = f'{NAMES[job]} ({of})'
    link = f'{os.environ["GITHUB_SERVER_URL"]}/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/'
    try:
        run, result = watch(job, title, commit, link)
        if result == 'waiting':
            print(annotation(NAMES[job], 'There was no Mac for this in time, or it has not finished yet. Nothing '
                                         'is lost. A release goes on by itself. Otherwise, use "Re-run failed jobs".'))
            with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
                output.write('waiting=true\n')
            return 0
        if result == 'failed':
            print(annotation(NAMES[job], f'It failed on the Mac, or somebody stopped it. The log: {link}{run}'))
            try:
                fetch(run, tries=1)
            except Failed:
                pass  # it has no files if it failed early
            return 1
        if job in TESTS:
            fetch(run)
    except Failed as error:
        print(annotation(NAMES[job], str(error)))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
