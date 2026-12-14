import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from . import qwen_client


class _FakeLock:
    def acquire(self, blocking=True):
        return True

    def release(self):
        return None


class _FakeCache:
    def __init__(self):
        self.values = {}
        self.timeouts = {}

    def lock(self, key, timeout=None, blocking_timeout=None):
        return _FakeLock()

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value, timeout=None):
        self.values[key] = value
        self.timeouts[key] = timeout
        return True

    def delete(self, key):
        self.timeouts.pop(key, None)
        return self.values.pop(key, None) is not None


class QwenClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_openai_compatible_request_uses_server_key_and_configured_model(self):
        request = httpx.Request(
            "POST", "https://lab.vr-pro.ru:8530/v1/chat/completions"
        )
        response = httpx.Response(
            200,
            json={"choices": [{"message": {"content": "  Найдено [1].  "}}]},
            request=request,
        )
        mock_client = MagicMock()
        mock_client.post.return_value = response

        with (
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(qwen_client, "QWEN_API_BASE", "https://lab.vr-pro.ru:8530/v1"),
            patch.object(qwen_client, "QWEN_MODEL", "Qwen3.8-27B-Multimodal"),
            patch.object(qwen_client, "_http_client", None),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock) as wait_slot,
            patch.object(qwen_client.atexit, "register") as register,
            patch.object(qwen_client.httpx, "Client", return_value=mock_client) as client_factory,
        ):
            answer = await qwen_client.complete_chat("Вопрос по учебнику")

        self.assertEqual(answer, "Найдено [1].")
        wait_slot.assert_awaited_once()
        client_factory.assert_called_once()
        register.assert_called_once_with(mock_client.close)
        args, kwargs = mock_client.post.call_args
        self.assertEqual(args[0], "https://lab.vr-pro.ru:8530/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture-secret")
        self.assertEqual(
            kwargs["json"],
            {
                "model": "Qwen3.8-27B-Multimodal",
                "temperature": 0.2,
                "max_tokens": 1024,
                "messages": [{"role": "user", "content": "Вопрос по учебнику"}],
            },
        )
        self.assertFalse(client_factory.call_args.kwargs["follow_redirects"])
        timeout = client_factory.call_args.kwargs["timeout"]
        self.assertEqual(timeout.read, 40.0)
        self.assertEqual(timeout.connect, 5.0)
        limits = client_factory.call_args.kwargs["limits"]
        self.assertEqual(limits.max_connections, 10)
        self.assertEqual(limits.max_keepalive_connections, 5)

    async def test_http_client_is_reused_for_keep_alive_connections(self):
        request = httpx.Request(
            "POST", "https://lab.vr-pro.ru:8530/v1/chat/completions"
        )
        responses = [
            httpx.Response(
                200, json={"choices": [{"message": {"content": "Ответ [1]"}}]}, request=request
            ),
            httpx.Response(
                200, json={"choices": [{"message": {"content": "Ещё ответ [1]"}}]}, request=request
            ),
        ]
        mock_client = MagicMock()
        mock_client.post.side_effect = responses

        with (
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(qwen_client, "_http_client", None),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock),
            patch.object(qwen_client.atexit, "register"),
            patch.object(qwen_client.httpx, "Client", return_value=mock_client) as client_factory,
        ):
            first = await qwen_client.complete_chat("Первый вопрос")
            second = await qwen_client.complete_chat("Второй вопрос")

        self.assertEqual(first, "Ответ [1]")
        self.assertEqual(second, "Ещё ответ [1]")
        client_factory.assert_called_once()
        self.assertEqual(mock_client.post.call_count, 2)

    async def test_provider_timeout_opens_circuit_and_skips_following_requests(self):
        fake_cache = _FakeCache()
        with (
            patch.object(qwen_client, "cache", fake_cache),
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(
                qwen_client, "_wait_for_request_slot", new_callable=AsyncMock
            ) as wait_slot,
            patch.object(
                qwen_client,
                "_post_completion",
                side_effect=httpx.ReadTimeout("provider timeout"),
            ) as post,
        ):
            first = await qwen_client.complete_chat("Первый вопрос")
            second = await qwen_client.complete_chat("Второй вопрос")

        self.assertEqual(first, "")
        self.assertEqual(second, "")
        self.assertEqual(
            fake_cache.get(qwen_client._QWEN_CIRCUIT_KEY), "ReadTimeout"
        )
        self.assertEqual(
            fake_cache.timeouts[qwen_client._QWEN_CIRCUIT_KEY],
            qwen_client.QWEN_CIRCUIT_COOLDOWN_SECONDS,
        )
        wait_slot.assert_awaited_once()
        self.assertEqual(post.call_count, 1)

    async def test_successful_response_closes_provider_circuit(self):
        fake_cache = _FakeCache()
        fake_cache.set(qwen_client._QWEN_CIRCUIT_KEY, "ReadTimeout", timeout=60)
        request = httpx.Request(
            "POST", "https://lab.vr-pro.ru:8530/v1/chat/completions"
        )
        response = httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Ответ [1]"}}]},
            request=request,
        )
        with (
            patch.object(qwen_client, "cache", fake_cache),
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(qwen_client, "_provider_circuit_is_open", return_value=False),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock),
            patch.object(qwen_client, "_post_completion", return_value=response),
        ):
            answer = await qwen_client.complete_chat("Вопрос")

        self.assertEqual(answer, "Ответ [1]")
        self.assertNotIn(qwen_client._QWEN_CIRCUIT_KEY, fake_cache.values)

    async def test_missing_key_skips_the_provider_request(self):
        with (
            patch.object(qwen_client, "QWEN_API_KEY", ""),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock) as wait_slot,
            patch.object(qwen_client.httpx, "Client") as client_factory,
        ):
            answer = await qwen_client.complete_chat("Вопрос")

        self.assertEqual(answer, "")
        wait_slot.assert_not_awaited()
        client_factory.assert_not_called()

    async def test_http_endpoint_is_required(self):
        with (
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(qwen_client, "QWEN_API_BASE", "http://lab.vr-pro.ru/v1"),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock) as wait_slot,
            patch.object(qwen_client.httpx, "Client") as client_factory,
        ):
            answer = await qwen_client.complete_chat("Вопрос")

        self.assertEqual(answer, "")
        wait_slot.assert_not_awaited()
        client_factory.assert_not_called()

    def test_api_key_file_takes_precedence_over_environment_fallback(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            key_file = Path(temporary_directory) / "qwen-api-key"
            key_file.write_text("fixture-file-key\n", encoding="utf-8")
            key_file.chmod(0o600)
            with patch.dict(
                os.environ,
                {"QWEN_API_KEY_FILE": str(key_file), "QWEN_API_KEY": "fallback-key"},
            ):
                self.assertEqual(qwen_client._load_api_key(), "fixture-file-key")

    def test_group_or_world_accessible_key_file_is_rejected(self):
        if os.name == "nt":
            self.skipTest("POSIX file permission bits are not available")
        with tempfile.TemporaryDirectory() as temporary_directory:
            key_file = Path(temporary_directory) / "qwen-api-key"
            key_file.write_text("fixture-file-key", encoding="utf-8")
            key_file.chmod(0o644)
            with patch.dict(
                os.environ,
                {"QWEN_API_KEY_FILE": str(key_file), "QWEN_API_KEY": "fallback-key"},
            ):
                self.assertEqual(qwen_client._load_api_key(), "")

    def test_environment_key_with_embedded_whitespace_is_rejected(self):
        with patch.dict(
            os.environ,
            {"QWEN_API_KEY_FILE": "", "QWEN_API_KEY": "fixture\nkey"},
        ):
            self.assertEqual(qwen_client._load_api_key(), "")

    def test_shared_rolling_window_caps_requests_at_five_per_minute(self):
        fake_cache = _FakeCache()
        with patch.object(qwen_client, "cache", fake_cache):
            for _ in range(5):
                self.assertEqual(qwen_client._reserve_request_slot(now=1000), 0)
            self.assertEqual(qwen_client._reserve_request_slot(now=1001), 59)
            self.assertEqual(qwen_client._reserve_request_slot(now=1060), 0)

    def test_content_blocks_are_reduced_to_text_only(self):
        content = [
            {"type": "text", "text": " Определение [1]. "},
            {"type": "image", "image": {"url": "ignored"}},
            {"type": "text", "text": "Второе предложение."},
        ]
        self.assertEqual(
            qwen_client._message_text(content),
            "Определение [1].\nВторое предложение.",
        )


    def test_api_timeout_is_bounded_and_invalid_value_uses_default(self):
        with patch.dict(os.environ, {"QWEN_API_TIMEOUT_SECONDS": "120"}):
            self.assertEqual(qwen_client._read_api_timeout(), 45.0)
        with patch.dict(os.environ, {"QWEN_API_TIMEOUT_SECONDS": "invalid"}):
            self.assertEqual(qwen_client._read_api_timeout(), 40.0)


if __name__ == "__main__":
    unittest.main()
