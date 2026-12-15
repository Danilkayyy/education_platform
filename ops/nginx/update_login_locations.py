"""Replace the production login locations with the versioned rate-limit snippet."""

import os
import re
import tempfile
from pathlib import Path


CONFIG = Path('/etc/nginx/sites-enabled/digital-textbook')
SNIPPET = '    include /etc/nginx/snippets/digital-textbook-login-locations.conf;\n'
LOGIN_BLOCKS = re.compile(
    r'(?ms)^    location = /login/ \{\n.*?^    \}\n\n'
    r'    location = /admin/login/ \{\n.*?^    \}\n'
)


def main():
    if not CONFIG.is_file():
        raise SystemExit(f'Nginx site config is missing: {CONFIG}')
    # sites-enabled commonly contains a symlink to sites-available.
    # Replace the target file atomically, preserving the link itself.
    config = CONFIG.resolve(strict=True)
    source = config.read_text(encoding='utf-8')
    if SNIPPET in source:
        print('Login location include is already installed.')
        return

    updated, replacements = LOGIN_BLOCKS.subn(SNIPPET, source)
    if replacements != 1:
        raise SystemExit(
            f'Expected one pair of login location blocks; found {replacements}. '
            'Nginx configuration was not changed.'
        )

    stat = config.stat()
    descriptor, temporary_name = tempfile.mkstemp(
        prefix='.digital-textbook-', suffix='.conf', dir=config.parent
    )
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as output:
            output.write(updated)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary_name, stat.st_mode & 0o777)
        os.chown(temporary_name, stat.st_uid, stat.st_gid)
        os.replace(temporary_name, config)
    finally:
        if os.path.exists(temporary_name):
            os.remove(temporary_name)

    print('Updated login location include.')


if __name__ == '__main__':
    main()
