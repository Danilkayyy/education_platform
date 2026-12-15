import unittest
from unittest.mock import AsyncMock, patch

import httpx

from . import qwen_client


class QwenUrlTests(unittest.TestCase):
    def test_requires_https_without_embedded_credentials_or_query(self):
        for value in ('http://example.org/v1', 'https://user:pass@example.org',
                      'https://example.org/v1?key=x', 'https://[broken', 'https://example.org:bad'):
            with self.subTest(value=value):
                self.assertFalse(qwen_client._valid_api_base(value))
        self.assertTrue(qwen_client._valid_api_base('https://example.org:8530/v1'))


class QwenResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_completion_opens_circuit(self):
        response = httpx.Response(200, json={'choices': []})
        with (
            patch.object(qwen_client, 'QWEN_API_KEY', 'fixture-key'),
            patch.object(qwen_client, '_provider_circuit_is_open', return_value=False),
            patch.object(qwen_client, '_wait_for_request_slot', new_callable=AsyncMock),
            patch.object(qwen_client, '_post_completion', return_value=response),
            patch.object(qwen_client, '_open_provider_circuit') as opened,
        ):
            self.assertEqual(await qwen_client.complete_chat('Вопрос'), '')
        opened.assert_called_once_with('invalid_completion')
