import unittest
from io import StringIO
from unittest.mock import Mock, patch

from django.core.management.base import CommandError

from .management.commands.check_ai_worker import Command


class CheckAiWorkerTests(unittest.TestCase):
    def test_running_worker_with_index_is_ready(self):
        output = StringIO()
        with patch("core.management.commands.check_ai_worker.cache", new=Mock()) as cache:
            cache.get.side_effect = [{"ready": True, "provider_configured": True, "vectors": 1329}, True]
            Command(stdout=output).handle(timeout=0)
        self.assertIn("1329 indexed fragments", output.getvalue())

    def test_stale_index_is_not_ready_without_a_worker_heartbeat(self):
        with patch("core.management.commands.check_ai_worker.cache", new=Mock()) as cache:
            cache.get.side_effect = [{"ready": True, "provider_configured": True, "vectors": 1329}, None]
            with self.assertRaises(CommandError):
                Command().handle(timeout=0)

    def test_waits_until_the_worker_finishes_loading(self):
        command_module = "core.management.commands.check_ai_worker"
        with (
            patch(f"{command_module}.cache", new=Mock()) as cache,
            patch(f"{command_module}.monotonic", side_effect=[10, 11]) as monotonic,
            patch(f"{command_module}.sleep") as sleep,
        ):
            cache.get.side_effect = [None, {"ready": True, "provider_configured": True, "vectors": 1329}, True]
            Command(stdout=StringIO()).handle(timeout=4)
        sleep.assert_called_once_with(1)
        self.assertEqual(monotonic.call_count, 2)
