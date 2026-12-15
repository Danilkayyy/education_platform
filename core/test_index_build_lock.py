from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from .index_build_lock import IndexBuildBusy, index_build_lock


class IndexBuildLockTests(SimpleTestCase):
    def test_releases_postgres_lock_after_failure(self):
        connection = MagicMock(vendor='postgresql')
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (True,)
        with patch('core.index_build_lock.connection', connection):
            with self.assertRaisesRegex(ValueError, 'failed'):
                with index_build_lock():
                    raise ValueError('failed')
        self.assertIn('pg_advisory_unlock', cursor.execute.call_args.args[0])

    def test_rejects_concurrent_build(self):
        connection = MagicMock(vendor='postgresql')
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (False,)
        with patch('core.index_build_lock.connection', connection):
            with self.assertRaises(IndexBuildBusy):
                with index_build_lock():
                    self.fail('Build must not start')
        self.assertEqual(cursor.execute.call_count, 1)
