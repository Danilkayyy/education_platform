import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

if os.name == 'posix':
    from ops.backup import digital_textbook_backup as backup


@skipUnless(os.name == 'posix', 'Backup tooling requires POSIX')
class BackupVerificationTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "database.dump").write_bytes(b"database")
        (self.root / "media.tar.gz").write_bytes(b"media")
        manifest = {"sha256": {name: backup._sha256(self.root / name)
                                for name in ("database.dump", "media.tar.gz")}}
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_valid_backup_is_verified(self):
        self.assertTrue(backup.verify_backup(self.root))

    def test_corrupted_artifact_is_rejected(self):
        (self.root / "database.dump").write_bytes(b"corrupted")
        with self.assertRaises(RuntimeError):
            backup.verify_backup(self.root)

    def test_retention_ignores_unrelated_directories(self):
        for name in ("backup-20260101T000000Z", "backup-20260102T000000Z", "backup-manual"):
            (self.root / name).mkdir()
        with patch.object(backup, "BACKUP_ROOT", self.root), patch.object(backup, "RETENTION_COUNT", 1):
            backup._prune_old_backups()
        self.assertFalse((self.root / "backup-20260101T000000Z").exists())
        self.assertTrue((self.root / "backup-20260102T000000Z").exists())
        self.assertTrue((self.root / "backup-manual").exists())

    def test_concurrent_backup_is_rejected(self):
        with patch.object(backup, "BACKUP_ROOT", self.root):
            with backup._backup_lock():
                with self.assertRaises(backup.BackupAlreadyRunning):
                    with backup._backup_lock():
                        pass

    def test_invalid_previous_status_does_not_break_next_backup(self):
        status = self.root / 'status.json'
        with patch.object(backup, 'STATUS_FILE', status):
            for value in ([], None, {'last_success': 123}):
                status.write_text(json.dumps(value), encoding='utf-8')
                self.assertIsNone(backup._read_previous_success())
