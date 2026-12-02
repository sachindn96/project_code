import re
import httpx
from pydantic import BaseModel


class ContextCitation(BaseModel):
    source_type: str  # "documentation" | "web_search" | "github" | "mcp"
    url: str
    title: str
    snippet: str
    untrusted: bool = True


async def fetch_documentation(url: str, max_chars: int = 8000) -> ContextCitation:
    """Fetch a documentation URL and strip HTML tags into clean text."""
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": "AgenticAICoder/0.1"})
        resp.raise_for_status()
        raw = resp.text

    title_match = re.search(r"<title>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
    title = title_match.group(1).strip() if title_match else url
    text = re.sub(r"<script.*?</script>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()[:max_chars]

    return ContextCitation(
        source_type="documentation",
        url=url,
        title=title,
        snippet=text,
    )


async def search_web_duckduckgo(query: str, max_results: int = 5) -> list[ContextCitation]:
    """Perform a lightweight web search using DuckDuckGo Instant Answer API."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
        )
        resp.raise_for_status()
        data = resp.json()

    results: list[ContextCitation] = []
    if data.get("AbstractText"):
        results.append(
            ContextCitation(
                source_type="web_search",
                url=data.get("AbstractURL") or "",
                title=data.get("Heading") or query,
                snippet=data["AbstractText"],
            )
        )
    for topic in data.get("RelatedTopics", [])[:max_results]:
        if isinstance(topic, dict) and topic.get("Text"):
            results.append(
                ContextCitation(
                    source_type="web_search",
                    url=topic.get("FirstURL", ""),
                    title=topic.get("Text", "")[:80],
                    snippet=topic.get("Text", ""),
                )
            )
    return results[:max_results]
