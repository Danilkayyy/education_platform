from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from .models import AIJob
from .views import _admit_ai_job


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL transaction isolation")
class AiAdmissionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.user_id = get_user_model().objects.create_user(username="admission-test").pk

    def _concurrent_admission(self, accepted):
        entered = Event()
        proceed = Event()
        second_started = Event()
        key = uuid4()

        def reserve(_job_id, user_id=None):
            entered.set()
            if not proceed.wait(10):
                raise TimeoutError("Test did not release reservation")
            return accepted

        def admit(second=False):
            close_old_connections()
            try:
                if second:
                    second_started.set()
                job, created = _admit_ai_job(self.user_id, "Вопрос", key, "fingerprint")
                return (str(job.pk) if job else None, created)
            finally:
                close_old_connections()

        with patch("core.views.reserve_ai_slot", side_effect=reserve) as reserve_slot:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(admit)
                try:
                    self.assertTrue(entered.wait(10))
                    second = pool.submit(admit, True)
                    self.assertTrue(second_started.wait(10))
                    self.assertFalse(second.done())
                finally:
                    proceed.set()
                results = first.result(timeout=15), second.result(timeout=15)
            return results, reserve_slot.call_count

    def test_rejected_job_is_never_visible_to_a_concurrent_retry(self):
        results, reservations = self._concurrent_admission(False)
        self.assertEqual(results, ((None, False), (None, False)))
        self.assertEqual(reservations, 2)
        self.assertFalse(AIJob.objects.exists())

    def test_accepted_job_is_reused_by_a_concurrent_retry(self):
        results, reservations = self._concurrent_admission(True)
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual((results[0][1], results[1][1]), (True, False))
        self.assertEqual(reservations, 1)
        self.assertEqual(AIJob.objects.count(), 1)
