"""Credential regressions using released WebRouter and offline HTTP transports."""

import asyncio
import json
import logging
import os

import httpx
import pytest

from gpt_researcher_webrouter import WebRouterSearch


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    for name in list(os.environ):
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("EXA_API_KEY", "synthetic-ambient-exa")
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-ambient-tavily")


@pytest.mark.parametrize("in_loop", [False, True])
@pytest.mark.parametrize("explicit", [False, True])
def test_selected_provider_credentials(monkeypatch, caplog, explicit, in_loop):
    monkeypatch.setenv("WEBROUTER_PROVIDER", "exa")
    if explicit:
        monkeypatch.setenv("WEBROUTER_API_KEY", "synthetic-explicit-exa")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"results": [{"url": "https://example.com/", "title": "Example"}]})

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, request: transport.handle_request(request))
    adapter = WebRouterSearch("q")

    async def call():
        return adapter.search()

    with caplog.at_level(logging.WARNING):
        results = asyncio.run(call()) if in_loop else adapter.search()
    if explicit:
        assert results == [{"href": "https://example.com/", "body": "", "title": "Example"}]
        assert len(requests) == 1
        assert requests[0].headers["x-api-key"] == "synthetic-explicit-exa"
        assert requests[0].url.host == "api.exa.ai"
        assert json.loads(requests[0].content)["query"] == "q"
    else:
        assert results == []
        assert requests == []
    assert "synthetic-" not in caplog.text


def test_auto_excludes_ambient_keyed_members(monkeypatch):
    from web_router.providers.auto import AutoProvider

    observed = []
    tavily_keys = []

    def inspect_members(self, request):
        for position, name in self._eligible(request):
            observed.append(name)
            if name == "tavily":
                member = self._member(position)
                tavily_keys.append(member.api_key)
        raise RuntimeError("inspection complete")

    monkeypatch.setattr(AutoProvider, "_search", inspect_members)
    assert WebRouterSearch("q").search() == []
    assert observed
    assert "exa" not in observed
    # Tavily has a separate anonymous tier; its ambient keyed entry is absent.
    assert observed.count("tavily") == 1
    assert tavily_keys == [None]


@pytest.mark.parametrize("provider", [None, "auto"])
def test_explicit_key_requires_selected_provider(monkeypatch, caplog, provider):
    monkeypatch.setenv("WEBROUTER_API_KEY", "synthetic-explicit-exa")
    if provider:
        monkeypatch.setenv("WEBROUTER_PROVIDER", provider)
    assert WebRouterSearch("q").search() == []
    assert "requires a specific WEBROUTER_PROVIDER" in caplog.text
    assert "synthetic-" not in caplog.text
