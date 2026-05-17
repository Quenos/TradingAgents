import json
from urllib.error import HTTPError

import pytest

from tradingagents.dataflows import reddit


class DummyResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def test_authenticated_fetch_requests_token_and_uses_oauth_search(monkeypatch):
    token_calls = []
    search_calls = []

    monkeypatch.setenv("REDDIT_CLIENT_ID", "client-id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("REDDIT_USER_AGENT", "tradingagents-test/1.0")

    def fake_post(url, *, auth, data, headers, timeout):
        token_calls.append({"url": url, "auth": auth, "data": data, "headers": headers, "timeout": timeout})

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"access_token": "oauth-token"}

        return Response()

    def fake_get(url, *, params, headers, timeout):
        search_calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"data": {"children": [{"data": {"title": "META discussion"}}]}}

        return Response()

    monkeypatch.setattr(reddit.requests, "post", fake_post)
    monkeypatch.setattr(reddit.requests, "get", fake_get)

    posts = reddit._fetch_subreddit("META", "stocks", 3, 2.5)

    assert posts == [{"title": "META discussion"}]
    assert token_calls == [
        {
            "url": "https://www.reddit.com/api/v1/access_token",
            "auth": ("client-id", "client-secret"),
            "data": {"grant_type": "client_credentials"},
            "headers": {"User-Agent": "tradingagents-test/1.0"},
            "timeout": 2.5,
        }
    ]
    assert search_calls[0]["url"] == "https://oauth.reddit.com/r/stocks/search"
    assert search_calls[0]["params"] == {
        "q": "META",
        "restrict_sr": "on",
        "sort": "new",
        "t": "week",
        "limit": 3,
    }
    assert search_calls[0]["headers"]["Authorization"] == "Bearer oauth-token"
    assert search_calls[0]["headers"]["User-Agent"] == "tradingagents-test/1.0"


def test_no_credentials_uses_public_endpoint(monkeypatch):
    captured = []
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)

    def fake_urlopen(request, timeout):
        captured.append((request.full_url, dict(request.header_items()), timeout))
        return DummyResponse({"data": {"children": [{"data": {"title": "public post"}}]}})

    monkeypatch.setattr(reddit, "urlopen", fake_urlopen)

    posts = reddit._fetch_subreddit("AAPL", "investing", 2, 1.0)

    assert posts == [{"title": "public post"}]
    assert captured[0][0].startswith("https://www.reddit.com/r/investing/search.json?")
    assert "Authorization" not in captured[0][1]


def test_auth_failure_is_graceful(monkeypatch, caplog):
    monkeypatch.setenv("REDDIT_CLIENT_ID", "client-id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "client-secret")

    def fake_post(*args, **kwargs):
        raise reddit.requests.RequestException("blocked")

    monkeypatch.setattr(reddit.requests, "post", fake_post)

    assert reddit._fetch_subreddit("MSFT", "stocks", 5, 1.0) == []
    assert "client-secret" not in caplog.text


def test_public_fetch_failure_is_graceful(monkeypatch):
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)

    def fake_urlopen(request, timeout):
        raise HTTPError(request.full_url, 403, "Blocked", hdrs=None, fp=None)

    monkeypatch.setattr(reddit, "urlopen", fake_urlopen)

    assert reddit._fetch_subreddit("TSLA", "wallstreetbets", 5, 1.0) == []
