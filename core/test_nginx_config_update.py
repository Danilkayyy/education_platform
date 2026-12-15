import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from ops.nginx import update_login_locations as update


@skipUnless(os.name == 'posix', 'Nginx configuration requires POSIX')
class NginxConfigUpdateTests(TestCase):
    def test_preserves_sites_enabled_symlink(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / 'available.conf'
            target.write_text(
                '    location = /login/ {\n    }\n\n'
                '    location = /admin/login/ {\n    }\n', encoding='utf-8'
            )
            link = root / 'enabled.conf'
            link.symlink_to(target)
            with patch.object(update, 'CONFIG', link), patch.object(update.os, 'chown'):
                update.main()
                update.main()
            self.assertTrue(link.is_symlink())
            self.assertIn(update.SNIPPET, target.read_text(encoding='utf-8'))
