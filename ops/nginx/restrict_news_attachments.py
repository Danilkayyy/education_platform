"""Restrict direct news attachment access after deploying the download view."""

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path

CONFIG = Path('/etc/nginx/sites-enabled/digital-textbook')
BLOCK = re.compile(r'(?ms)^    location \^~ /media/news/files/ \{\n.*?^    \}\n')
REPLACEMENT = '    location ^~ /media/news/files/ {\n        return 404;\n    }\n'


def restrict_attachment_location(source):
    matches = list(BLOCK.finditer(source))
    if len(matches) != 1:
        raise ValueError(f'Expected one news attachment location, found {len(matches)}')
    return BLOCK.sub(lambda _: REPLACEMENT, source, count=1)


def replace_file(path, content):
    metadata = path.stat()
    descriptor, temporary = tempfile.mkstemp(prefix='.news-location-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, metadata.st_mode & 0o777)
        os.chown(temporary, metadata.st_uid, metadata.st_gid)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Validate and reload Nginx')
    args = parser.parse_args()
    path = CONFIG.resolve(strict=True)
    original = path.read_text(encoding='utf-8')
    updated = restrict_attachment_location(original)
    if updated == original:
        print('News attachment restriction is already installed.')
        return
    if not args.apply:
        print('Restriction is ready. Use --apply after deploying the attachment view.')
        return
    replace_file(path, updated)
    try:
        subprocess.run(['nginx', '-t'], check=True)
        subprocess.run(['systemctl', 'reload', 'nginx'], check=True)
    except Exception:
        replace_file(path, original)
        raise
    print('News attachment restriction installed.')


if __name__ == '__main__':
    main()
