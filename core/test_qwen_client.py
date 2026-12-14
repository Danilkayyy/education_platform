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

    def lock(self, key, timeout=None, blocking_timeout=None):
        return _FakeLock()

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value, timeout=None):
        self.values[key] = value
        return True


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
        mock_client = AsyncMock()
        mock_client.post.return_value = response
        mock_context = MagicMock()
        mock_context.__aenter__ = AsyncMock(return_value=mock_client)
        mock_context.__aexit__ = AsyncMock(return_value=None)

        with (
            patch.object(qwen_client, "QWEN_API_KEY", "fixture-secret"),
            patch.object(qwen_client, "QWEN_API_BASE", "https://lab.vr-pro.ru:8530/v1"),
            patch.object(qwen_client, "QWEN_MODEL", "Qwen3.8-27B-Multimodal"),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock) as wait_slot,
            patch.object(qwen_client.httpx, "AsyncClient", return_value=mock_context) as client_factory,
        ):
            answer = await qwen_client.complete_chat("Вопрос по учебнику")

        self.assertEqual(answer, "Найдено [1].")
        wait_slot.assert_awaited_once()
        client_factory.assert_called_once()
        args, kwargs = mock_client.post.await_args
        self.assertEqual(args[0], "https://lab.vr-pro.ru:8530/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture-secret")
        self.assertEqual(
            kwargs["json"],
            {
                "model": "Qwen3.8-27B-Multimodal",
                "temperature": 0.2,
                "max_tokens": 500,
                "messages": [{"role": "user", "content": "Вопрос по учебнику"}],
            },
        )
        self.assertFalse(client_factory.call_args.kwargs["follow_redirects"])

    async def test_missing_key_skips_the_provider_request(self):
        with (
            patch.object(qwen_client, "QWEN_API_KEY", ""),
            patch.object(qwen_client, "_wait_for_request_slot", new_callable=AsyncMock) as wait_slot,
            patch.object(qwen_client.httpx, "AsyncClient") as client_factory,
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
            patch.object(qwen_client.httpx, "AsyncClient") as client_factory,
        ):
            answer = await qwen_client.complete_chat("Вопрос")

        self.assertEqual(answer, "")
        wait_slot.assert_not_awaited()
        client_factory.assert_not_called()

    def test_api_key_file_takes_precedence_over_environment_fallback(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            key_file = Path(temporary_directory) / "qwen-api-key"
            key_file.write_text("fixture-file-key\n", encoding="utf-8")
            with patch.dict(
                os.environ,
                {"QWEN_API_KEY_FILE": str(key_file), "QWEN_API_KEY": "fallback-key"},
            ):
                self.assertEqual(qwen_client._load_api_key(), "fixture-file-key")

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


if __name__ == "__main__":
    unittest.main()
