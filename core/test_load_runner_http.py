from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from . import monitoring_load_runner as runner


class LoadRunnerHttpTests(IsolatedAsyncioTestCase):
    async def test_redirect_is_counted_as_error_and_never_followed(self):
        client = Mock()

        @asynccontextmanager
        async def stream(*args, **kwargs):
            yield SimpleNamespace(status_code=302, aread=read_body)

        async def read_body():
            return b"redirect"

        client.stream.side_effect = stream

        class ClientContext:
            async def __aenter__(self):
                return client

            async def __aexit__(self, *args):
                return False

        state = {}
        paths = {"catalog": "/catalog/", "textbook": "/book/{page}", "pdf": "/pdf/{page}",
                 "news": "/news/", "ai_status": "/status/"}
        with (
            patch.multiple(runner, VIRTUAL_USERS=1, RAMP_SECONDS=0, TEST_DURATION_SECONDS=0.03),
            patch.object(runner.httpx, "AsyncClient", return_value=ClientContext()),
            patch.object(runner.cache, "get", return_value=False),
            patch.object(runner.cache, "set"),
            patch.object(runner, "add_journal_event"),
            patch.object(runner.random, "random", return_value=0.75),
            patch.object(runner.random, "uniform", return_value=0.001),
        ):
            await runner._run_users("test", {"host": "example.test", "base_url": "https://example.test"},
                                    state, ["session"], (paths, [], [], 1))

        self.assertGreater(state["requests_total"], 0)
        self.assertEqual(state["errors"], state["requests_total"])
        self.assertTrue(all(call.kwargs["follow_redirects"] is False
                            for call in client.stream.call_args_list))
