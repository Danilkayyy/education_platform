from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ops.systemd.digital_textbook_compose import validate_release


class MaintenanceReleaseTests(TestCase):
    def test_only_deployed_release_directories_are_accepted(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / 'education-platform-live-abc123'
            release.mkdir()
            (release / 'compose.server.yaml').touch()
            self.assertEqual(validate_release(release, root), release.resolve())
            other = root / 'other'
            other.mkdir()
            (other / 'compose.server.yaml').touch()
            with self.assertRaises(ValueError):
                validate_release(other, root)

    def test_release_without_compose_is_rejected(self):
        with TemporaryDirectory() as temporary:
            release = Path(temporary) / 'education-platform-live-abc'
            release.mkdir()
            with self.assertRaises(ValueError):
                validate_release(release, temporary)
