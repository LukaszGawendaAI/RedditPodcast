import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from twitter_fetcher import fetch_all_twitter_data


class TwitterSourceTests(unittest.IsolatedAsyncioTestCase):
    async def fetch(self, env):
        self.requests = []

        def respond(request):
            self.requests.append(request)
            if request.url.host == "api.twitterapi.io":
                return httpx.Response(410, json={"code": "service_discontinued"})
            if request.url.path == "/twitter/user/last_tweets":
                return httpx.Response(200, json={"data": {"tweets": [{"text": "post"}]}})
            return httpx.Response(200, json={"tweets": [{"text": "match"}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch.dict(os.environ, env, clear=True), patch("asyncio.sleep", new_callable=AsyncMock):
                return await fetch_all_twitter_data(client, handles=["alice"], queries=["news"])

    async def test_retired_source_never_adds_errors_to_the_report(self):
        for config in ({}, {"TWITTER_API_BASE_URL": "https://API.twitterapi.io/"}):
            with self.subTest(config=config):
                result = await self.fetch({"TWITTER_API_KEY": "old", **config})
                self.assertEqual(result, ("", []))
                self.assertEqual(self.requests, [])

    async def test_custom_source_keeps_both_reads(self):
        text, tweets = await self.fetch({
            "TWITTER_API_KEY": "custom",
            "TWITTER_API_BASE_URL": "https://reader.example/",
        })
        self.assertEqual([t["text"] for t in tweets], ["post", "match"])
        self.assertIn("post", text)
        self.assertIn("match", text)
        self.assertEqual([r.url.path for r in self.requests], [
            "/twitter/user/last_tweets", "/twitter/tweet/advanced_search",
        ])
        for request in self.requests:
            self.assertEqual(request.url.host, "reader.example")
            self.assertEqual(request.headers["X-API-Key"], "custom")

    async def test_no_key_still_skips_twitter(self):
        self.assertEqual(await self.fetch({}), ("", []))
        self.assertEqual(self.requests, [])
