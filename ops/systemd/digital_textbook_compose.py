#!/usr/bin/env python3
"""Run maintenance commands against the currently deployed Compose release."""
import os
import subprocess
import sys
from pathlib import Path

WORKSPACES = Path('/home/obuhov/workspaces')
WEB_CONTAINER = 'digital-textbook-server-web-1'
DOCKER = '/usr/bin/docker'


def validate_release(value, workspaces=WORKSPACES):
    release = Path(value).resolve(strict=True)
    root = Path(workspaces).resolve(strict=True)
    if release.parent != root or not release.name.startswith('education-platform-live-'):
        raise ValueError('Unexpected deployed release directory')
    if not (release / 'compose.server.yaml').is_file():
        raise ValueError('Deployed Compose file is missing')
    return release


def main():
    if len(sys.argv) < 2:
        raise SystemExit('A maintenance command is required')
    directory = subprocess.check_output([
        DOCKER, 'inspect', '--format', '{{index .Config.Labels "com.docker.compose.project.working_dir"}}',
        WEB_CONTAINER,
    ], text=True).strip()
    release = validate_release(directory)
    args = [
        DOCKER, 'compose', '--project-name', 'digital-textbook-server',
        '--env-file', '/etc/digital-textbook.env',
        '--env-file', '/etc/digital-textbook-db.env',
        '-f', str(release / 'compose.server.yaml'),
        'run', '--rm', '--no-deps', 'web', *sys.argv[1:],
    ]
    os.execv(DOCKER, args)


if __name__ == '__main__':
    main()
