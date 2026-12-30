#!/usr/bin/env python3
"""Let a release that stopped go on by itself, if that can help.

The last job of release.yml calls this when nothing was published. It starts
retry.yml, which runs the jobs again that did not work. That helps

  - if GitHub had no machine for a job, or if a job waited for a Mac as long as a
    job may run, and ended with the step "Continue later". Nothing is wrong then.
  - if a job failed for the first time, because downloads and emulators do so now
    and then. The jobs that let a Mac do the work tried it twice already, see
    run-on-mac.py.

If the release goes on, the output is again=true, and nobody has to know.

Environment: GH_TOKEN, which may start workflows, and what GitHub sets in each job
"""
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from github import NoAnswer, ask  # noqa: E402

MOST_ATTEMPTS = 10  # Each can wait for a Mac for almost 6 hours.
WAITING = ('no machine', 'no Mac yet')


def insist(path, send=None):
    """Ask GitHub, for half an hour if necessary."""
    for left in range(59, -1, -1):
        try:
            return ask(path, send)
        except NoAnswer as error:
            print(f'GitHub: {error}', flush=True)
            if not left:
                raise
            time.sleep(30)


def problems(run, attempt):
    """Return {job: what was wrong} for the jobs that did not work."""
    found = {}
    for job in insist(f'actions/runs/{run}/attempts/{attempt}/jobs?per_page=100')['jobs']:
        if job['conclusion'] in ('success', 'skipped', None):
            continue
        failed = [step['name'] for step in job['steps'] if step['conclusion'] == 'failure']
        if not job['runner_id']:
            found[job['name']] = 'no machine'
        elif 'Continue later' in failed:
            found[job['name']] = 'no Mac yet'
        elif job['conclusion'] != 'failure':
            found[job['name']] = 'stopped by a person, or by GitHub after its longest time'
        elif any(name.endswith(' on a Mac') for name in failed):
            found[job['name']] = 'failed twice'
        else:
            found[job['name']] = 'failed'
    return found


def can_help(now, before, attempt):
    """Return whether to run these jobs again, which had these problems now and before."""
    return attempt < MOST_ATTEMPTS and bool(now) and all(
        problem in WAITING or problem == 'failed' and before.get(job) != 'failed' for job, problem in now.items())


def main():
    run, attempt = os.environ['GITHUB_RUN_ID'], int(os.environ['GITHUB_RUN_ATTEMPT'])
    now = problems(run, attempt)
    before = problems(run, attempt - 1) if attempt > 1 else {}
    for job, problem in now.items():
        print(f'{job}: {problem}' + (', and also the time before' if before.get(job) == problem == 'failed' else ''))
    if not can_help(now, before, attempt):
        print('Trying again does not help.')
        return
    insist('actions/workflows/retry.yml/dispatches', {'ref': 'main', 'inputs': {'run': run}})
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write('again=true\n')
    print('This goes on in 15 minutes, see the workflow "Retry".')


if __name__ == '__main__':
    main()
