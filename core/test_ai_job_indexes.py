from django.db import connection
from django.test import TestCase

from .models import AIJob


class AIJobCleanupIndexTests(TestCase):
    def test_partial_cleanup_indexes_are_installed(self):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(
                cursor, AIJob._meta.db_table
            )

        expected = {
            'core_aijob_running_updated': ['updated_at'],
            'core_aijob_queued_created': ['created_at'],
        }
        for name, columns in expected.items():
            with self.subTest(index=name):
                self.assertIn(name, constraints)
                self.assertTrue(constraints[name]['index'])
                self.assertEqual(constraints[name]['columns'], columns)
