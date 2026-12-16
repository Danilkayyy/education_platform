import time
from concurrent.futures import ThreadPoolExecutor
from unittest import SkipTest
from unittest.mock import patch
from uuid import uuid4

import redis
from django.conf import settings
from django.test import SimpleTestCase, override_settings

from . import ai_queue


@override_settings(AI_MAX_PENDING_JOBS=2, AI_MAX_PENDING_JOBS_PER_USER=1, AI_QUEUE_RESERVATION_TTL=30)
class AiQueueReservationTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.redis_client = redis.Redis.from_url(
            settings.CELERY_BROKER_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        try:
            cls.redis_client.ping()
        except redis.RedisError as exc:
            raise SkipTest("AI queue reservation tests require the configured Redis service") from exc

    def setUp(self):
        self.key = f"test:digital-textbook:ai:{uuid4()}"
        self.users_key = f"{self.key}:users"
        self.user_prefix = f"{self.key}:user:"
        self.redis_client.delete(self.key, self.users_key)
        self.client_patch = patch("core.ai_queue._client", return_value=self.redis_client)
        self.key_patch = patch("core.ai_queue._RESERVATIONS_KEY", self.key)
        self.users_patch = patch("core.ai_queue._RESERVATION_USERS_KEY", self.users_key)
        self.prefix_patch = patch("core.ai_queue._USER_RESERVATIONS_PREFIX", self.user_prefix)
        self.client_patch.start()
        self.key_patch.start()
        self.users_patch.start()
        self.prefix_patch.start()
        self.addCleanup(self.prefix_patch.stop)
        self.addCleanup(self.users_patch.stop)
        self.addCleanup(self.key_patch.stop)
        self.addCleanup(self.client_patch.stop)
        self.addCleanup(self.redis_client.delete, self.key, self.users_key,
                        f"{self.user_prefix}101", f"{self.user_prefix}202")

    def test_capacity_is_enforced_and_retrying_the_same_job_is_idempotent(self):
        self.assertTrue(ai_queue.reserve_ai_slot("job-1"))
        self.assertTrue(ai_queue.reserve_ai_slot("job-1"))
        self.assertTrue(ai_queue.reserve_ai_slot("job-2"))
        self.assertFalse(ai_queue.reserve_ai_slot("job-3"))
        self.assertEqual(self.redis_client.zcard(self.key), 2)

    def test_releasing_a_job_frees_exactly_one_reservation(self):
        ai_queue.reserve_ai_slot("job-1")
        ai_queue.reserve_ai_slot("job-2")

        ai_queue.release_ai_slot("job-1")

        self.assertEqual(self.redis_client.zcard(self.key), 1)
        self.assertTrue(ai_queue.reserve_ai_slot("job-3"))

    def test_per_user_limit_is_atomic_and_releasing_the_job_frees_user_capacity(self):
        self.assertTrue(ai_queue.reserve_ai_slot("user-101-job-1", user_id=101))
        self.assertFalse(ai_queue.reserve_ai_slot("user-101-job-2", user_id=101))
        self.assertTrue(ai_queue.reserve_ai_slot("user-202-job-1", user_id=202))
        ai_queue.release_ai_slot("user-101-job-1")
        self.assertTrue(ai_queue.reserve_ai_slot("user-101-job-3", user_id=101))
        self.assertEqual(self.redis_client.zcard(f"{self.user_prefix}101"), 1)

    def test_expired_reservations_clear_user_membership_and_mapping(self):
        expired_at = time.time() - 1
        self.redis_client.zadd(self.key, {"expired-job": expired_at})
        self.redis_client.zadd(f"{self.user_prefix}101", {"expired-job": expired_at})
        self.redis_client.hset(self.users_key, "expired-job", "101")

        self.assertTrue(ai_queue.reserve_ai_slot("fresh-job", user_id=101))

        self.assertIsNone(self.redis_client.hget(self.users_key, "expired-job"))
        self.assertEqual(self.redis_client.zrange(f"{self.user_prefix}101", 0, -1), [b"fresh-job"])

    def test_expired_reservation_does_not_consume_capacity(self):
        self.redis_client.zadd(self.key, {"stale-job": time.time() - 1})

        self.assertTrue(ai_queue.reserve_ai_slot("job-1"))

        self.assertEqual(self.redis_client.zcard(self.key), 1)
        self.assertEqual(self.redis_client.zrange(self.key, 0, -1), [b"job-1"])

    def test_parallel_requests_cannot_overbook_the_worker(self):
        with ThreadPoolExecutor(max_workers=12) as executor:
            results = list(executor.map(ai_queue.reserve_ai_slot, [f"job-{i}" for i in range(12)]))

        self.assertEqual(sum(results), 2)
        self.assertEqual(self.redis_client.zcard(self.key), 2)
