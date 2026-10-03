"""MCP server that gives ChatGPT (or any MCP client) Scrapy-powered web scraping tools.

Each tool is an MCP Apps tool bound to one widget, `ui://widget/results.html`, which
ChatGPT renders inline. Every result also carries a plain-text summary for clients
without UI support.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import uvicorn
from mcp.server.apps import Apps
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from scrapy_mcp.runner import CrawlError, run_spider
from scrapy_mcp.safety import UnsafeURLError, check_url

WIDGET_URI = "ui://widget/results.html"
WIDGET_HTML = (Path(__file__).parent / "widget" / "results.html").read_text(encoding="utf-8")

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True)

Url = Annotated[str, Field(description="Absolute http(s) URL to fetch.")]

apps = Apps()
apps.add_html_resource(
    WIDGET_URI,
    WIDGET_HTML,
    name="Scrape results",
    description="Shows scraped pages, extracted values and crawl results.",
    prefers_border=True,
)


def _result(kind: str, data: dict[str, Any], summary: str) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=summary)],
        structured_content={"kind": kind, **data},
    )


def _error(message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=message)], is_error=True)


async def _checked(url: str) -> str | None:
    """Return an error message if the URL is unsafe, else None."""
    try:
        await asyncio.to_thread(check_url, url)
    except UnsafeURLError as exc:
        return str(exc)
    return None


@apps.tool(
    resource_uri=WIDGET_URI,
    title="Scrape a web page",
    description=(
        "Fetch a single web page and return its title, meta description, readable text "
        "(up to 20,000 characters) and outgoing links. Use this to read or summarize a page."
    ),
    annotations=READ_ONLY,
)
async def scrape_page(url: Url) -> CallToolResult:
    if err := await _checked(url):
        return _error(err)
    try:
        items = await run_spider("page", url)
    except CrawlError as exc:
        return _error(str(exc))
    if not items:
        return _error(f"No response from {url}")
    page = items[0]
    if "error" in page:
        return _error(f"Could not scrape {page['url']}: {page['error']}")
    summary = (
        f"# {page['title'] or page['url']}\nURL: {page['url']} (HTTP {page['status']})\n\n"
        f"{page['text']}\n\nLinks ({len(page['links'])}):\n" + "\n".join(page["links"][:50])
    )
    return _result("page", page, summary)


@apps.tool(
    resource_uri=WIDGET_URI,
    title="Extract data with selectors",
    description=(
        "Fetch a web page and return the values matched by named CSS or XPath selectors. "
        "Use Scrapy/parsel selector syntax, e.g. {'titles': 'h2.title::text', 'links': 'a::attr(href)'} "
        "for CSS, or {'prices': '//span[@class=\"price\"]/text()'} for XPath."
    ),
    annotations=READ_ONLY,
)
async def extract(
    url: Url,
    selectors: Annotated[
        dict[str, str],
        Field(description="Map of result name to selector.", min_length=1, max_length=20),
    ],
    selector_type: Annotated[
        Literal["css", "xpath"], Field(description="Selector language used by every selector.")
    ] = "css",
) -> CallToolResult:
    if err := await _checked(url):
        return _error(err)
    try:
        items = await run_spider(
            "extract", url, selectors=json.dumps(selectors), selector_type=selector_type
        )
    except CrawlError as exc:
        return _error(str(exc))
    if not items:
        return _error(f"No response from {url}")
    data = items[0]
    if "error" in data:
        return _error(f"Could not scrape {data['url']}: {data['error']}")
    summary = f"Extracted from {data['url']} (HTTP {data['status']}):\n" + json.dumps(
        data["results"], ensure_ascii=False, indent=2
    )
    return _result("extract", data, summary)


@apps.tool(
    resource_uri=WIDGET_URI,
    title="Crawl a website",
    description=(
        "Crawl a website starting from a URL, following links on the same host, and return the "
        "title and a short text snippet of each page. Use this to map or survey a site; then use "
        "scrape_page on the pages you need in full."
    ),
    annotations=READ_ONLY,
)
async def crawl_site(
    url: Url,
    max_pages: Annotated[int, Field(description="Maximum pages to visit.", ge=1, le=50)] = 10,
    max_depth: Annotated[int, Field(description="How many links deep to follow.", ge=0, le=3)] = 2,
    url_pattern: Annotated[
        str | None, Field(description="Optional regex; only follow links whose URL matches it.")
    ] = None,
) -> CallToolResult:
    if err := await _checked(url):
        return _error(err)
    if url_pattern:
        try:
            re.compile(url_pattern)
        except re.error as exc:
            return _error(f"Invalid url_pattern: {exc}")
    try:
        items = await run_spider(
            "crawl",
            url,
            max_pages=max_pages,
            max_depth=max_depth,
            timeout=90,
            url_pattern=url_pattern or "",
        )
    except CrawlError as exc:
        return _error(str(exc))
    pages = [p for p in items if "error" not in p]
    if not pages:
        reason = items[0]["error"] if items else "no pages returned"
        return _error(f"Could not crawl {url}: {reason}")
    summary = f"Crawled {len(pages)} page(s) from {url}:\n" + "\n".join(
        f"- {p['title'] or '(no title)'} — {p['url']}\n  {p['text_snippet'][:200]}" for p in pages
    )
    return _result("crawl", {"start_url": url, "pages": pages}, summary)


mcp = MCPServer(
    "scrapy-mcp",
    title="Scrapy Web Scraper",
    instructions=(
        "Web scraping tools powered by Scrapy. Use scrape_page to read a page, extract to pull "
        "specific fields with CSS/XPath selectors, and crawl_site to explore a site. "
        "robots.txt is respected; private and internal addresses are blocked."
    ),
    version="0.1.0",
    extensions=[apps],
)


async def healthz(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def create_app():
    """The ASGI app. Set MCP_AUTH_TOKEN to serve the endpoint at /mcp/<token> instead of /mcp."""
    token = os.environ.get("MCP_AUTH_TOKEN", "").strip()
    path = f"/mcp/{token}" if token else "/mcp"
    app = mcp.streamable_http_app(streamable_http_path=path, stateless_http=True, host="0.0.0.0")
    app.router.routes.append(Route("/healthz", healthz))
    return app


def main() -> None:
    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
        # The auth token is part of the URL path; keep it out of the logs.
        access_log=not os.environ.get("MCP_AUTH_TOKEN", "").strip(),
    )


if __name__ == "__main__":
    main()
