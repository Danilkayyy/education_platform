import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from .monitoring import _backup_status


class BackupStatusTests(SimpleTestCase):
    def status(self, payload):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'status.json'
            path.write_text(json.dumps(payload), encoding='utf-8')
            with patch('core.monitoring.BACKUP_STATUS_FILE', path):
                return _backup_status()

    def test_non_object_json_does_not_break_dashboard(self):
        for value in ([], None, 'invalid'):
            with self.subTest(value=value):
                self.assertFalse(self.status(value)['backup_healthy'])

    def test_future_timestamp_is_unhealthy_and_explained(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        result = self.status({'state': 'ok', 'last_success': future})
        self.assertFalse(result['backup_healthy'])
        self.assertIn('будущем', result['backup_status_text'])
