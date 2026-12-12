from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

import httpx

from ..core.config import settings


@dataclass
class WebResult:
    title: str
    url: str
    snippet: str
    domain: str
    retrieved_at: str


class WebSearchProvider:
    name = "none"
    available = False

    def search(self, query: str, max_results: int) -> list[WebResult]:  # pragma: no cover
        raise NotImplementedError


class NullWebSearch(WebSearchProvider):
    name = "disabled"
    available = False


class TavilyWebSearch(WebSearchProvider):
    name = "tavily"
    available = True

    def __init__(self, api_key: str, allowed_domains: list[str]) -> None:
        self.api_key = api_key
        self.allowed_domains = allowed_domains

    def search(self, query: str, max_results: int) -> list[WebResult]:
        payload: dict = {
            "api_key": self.api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
        }
        if self.allowed_domains:
            payload["include_domains"] = self.allowed_domains
        response = httpx.post(
            "https://api.tavily.com/search", json=payload, timeout=settings.web_timeout_seconds
        )
        response.raise_for_status()
        now = datetime.now(timezone.utc).isoformat()
        results = []
        for item in response.json().get("results", []):
            url = item.get("url", "")
            results.append(
                WebResult(
                    title=item.get("title", url),
                    url=url,
                    snippet=(item.get("content") or "").strip(),
                    domain=_domain(url),
                    retrieved_at=now,
                )
            )
        return results


class BraveWebSearch(WebSearchProvider):
    name = "brave"
    available = True

    def __init__(self, api_key: str, allowed_domains: list[str]) -> None:
        self.api_key = api_key
        self.allowed_domains = allowed_domains

    def search(self, query: str, max_results: int) -> list[WebResult]:
        params = {"q": query, "count": max_results}
        if self.allowed_domains:
            params["q"] = query + " (" + " OR ".join(f"site:{d}" for d in self.allowed_domains) + ")"
        response = httpx.get(
            "https://api.search.brave.com/res/v1/web/search",
            params=params,
            headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"},
            timeout=settings.web_timeout_seconds,
        )
        response.raise_for_status()
        now = datetime.now(timezone.utc).isoformat()
        results = []
        for item in response.json().get("web", {}).get("results", []):
            url = item.get("url", "")
            results.append(
                WebResult(
                    title=item.get("title", url),
                    url=url,
                    snippet=(item.get("description") or "").strip(),
                    domain=_domain(url),
                    retrieved_at=now,
                )
            )
        return results


def _domain(url: str) -> str:
    try:
        return url.split("//", 1)[-1].split("/", 1)[0].lower()
    except Exception:  # noqa: BLE001 - defensive only
        return ""


@lru_cache
def get_web_provider() -> WebSearchProvider:
    provider = settings.web_search_provider.strip().lower()
    domains = settings.web_domain_list
    if provider == "tavily" and settings.web_search_api_key:
        return TavilyWebSearch(settings.web_search_api_key, domains)
    if provider == "brave" and settings.web_search_api_key:
        return BraveWebSearch(settings.web_search_api_key, domains)
    return NullWebSearch()


def web_available() -> bool:
    return get_web_provider().available


def search_web(query: str, allowed_domains: list[str] | None = None) -> tuple[list[WebResult], str, str | None]:
    """Return (results, status, error). Never fabricates results."""
    provider = get_web_provider()
    if not provider.available:
        return [], "unavailable", "No web search provider is configured."

    try:
        results = provider.search(query, settings.max_web_results)
    except Exception as exc:  # noqa: BLE001 - record the failure, do not hide it
        return [], "error", str(exc)[:300]

    domains = allowed_domains if allowed_domains is not None else settings.web_domain_list
    if domains:
        results = [
            r
            for r in results
            if any(r.domain == d or r.domain.endswith("." + d) for d in domains)
        ]

    # Prefer official / regulator / academic sources for statutory questions.
    results.sort(key=lambda r: (not (r.domain.endswith(".gov") or r.domain.endswith(".gov.in") or r.domain.endswith(".edu")),))
    results = results[: settings.max_web_results]

    if not results:
        return [], "no_results", None
    return results, "used", None
