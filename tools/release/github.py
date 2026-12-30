"""Talk to GitHub, for the other programs in this folder.

Environment: GH_TOKEN, and GITHUB_REPOSITORY as GitHub sets it in each job
"""
import json
import os
import subprocess


class NoAnswer(Exception):
    """GitHub did not do what it was asked. Usually it does a minute later."""


def ask(path, send=None):
    """Read something about this repository, or send something."""
    command = ['gh', 'api', '-H', 'X-GitHub-Api-Version: 2022-11-28',
               f'repos/{os.environ["GITHUB_REPOSITORY"]}/{path}']
    if send is not None:
        command += ['--method', 'POST', '--input', '-']
    try:
        done = subprocess.run(command, input=json.dumps(send), capture_output=True, text=True, timeout=100)
        if done.returncode:
            raise NoAnswer(done.stderr.strip() or done.stdout.strip())
        return json.loads(done.stdout or '{}')
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise NoAnswer(str(error)) from error
