import asyncio
import unittest
import weakref
from unittest.mock import AsyncMock, patch

import httpx

from . import ai_chat


class GigaChatTokenTests(unittest.IsolatedAsyncioTestCase):
    async def test_rate_limited_token_request_retries_without_locking_itself(self):
        service = ai_chat.AIChatService.__new__(ai_chat.AIChatService)
        service._token_locks = weakref.WeakKeyDictionary()
        request = httpx.Request("POST", ai_chat.TOKEN_URL)
        replies = [
            httpx.Response(429, request=request),
            httpx.Response(200, json={"access_token": "fixture-token", "expires_in": 3600}, request=request),
        ]

        with (
            patch.object(ai_chat, "AUTH_KEY", "fixture-key"),
            patch.object(ai_chat, "_token_cache", {"token": None, "expires_at": 0}),
            patch.object(ai_chat.asyncio, "sleep", new_callable=AsyncMock) as sleep,
            patch.object(ai_chat.httpx, "AsyncClient") as client,
        ):
            post = client.return_value.__aenter__.return_value.post
            post.side_effect = replies
            token = await asyncio.wait_for(service._get_gigachat_token(), timeout=0.25)

        self.assertEqual(token, "fixture-token")
        self.assertEqual(post.await_count, 2)
        sleep.assert_awaited_once_with(0.5)
