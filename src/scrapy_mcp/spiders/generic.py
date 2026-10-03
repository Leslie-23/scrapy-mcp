"""The one spider behind every tool. Run with `scrapy runspider`, mode chosen by `-a mode=...`.

Modes:
  page     fetch one URL; yield title, text and links
  extract  fetch one URL; yield the values of named CSS/XPath selectors (`-a selectors=<json>`)
  crawl    follow same-site links from a start URL; yield a short summary per page
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import scrapy
from scrapy.http import TextResponse

MAX_TEXT_CHARS = 20_000
MAX_LINKS = 200
SNIPPET_CHARS = 500

TEXT_XPATH = "//body//text()[not(ancestor::script or ancestor::style or ancestor::noscript or ancestor::template)]"


def clean_text(response: TextResponse) -> str:
    return " ".join(" ".join(response.xpath(TEXT_XPATH).getall()).split())


def page_title(response: TextResponse) -> str | None:
    title = response.css("title::text").get()
    return " ".join(title.split()) if title else None


class GenericSpider(scrapy.Spider):
    name = "generic"
    custom_settings = {
        "DOWNLOADER_MIDDLEWARES": {"scrapy_mcp.middleware.SafetyMiddleware": 50},
    }

    def __init__(
        self,
        mode: str = "page",
        url: str = "",
        selectors: str = "{}",
        selector_type: str = "css",
        url_pattern: str = "",
        **kwargs,
    ):
        super().__init__(**kwargs)
        if mode not in {"page", "extract", "crawl"}:
            raise ValueError(f"Unknown mode {mode!r}")
        self.mode = mode
        self.start_url = url
        self.selectors: dict[str, str] = json.loads(selectors)
        self.selector_type = selector_type
        self.url_pattern = re.compile(url_pattern) if url_pattern else None
        self.site = urlsplit(url).hostname or ""

    async def start(self):
        yield scrapy.Request(self.start_url, callback=self.parse, errback=self.on_error)

    def parse(self, response):
        if not isinstance(response, TextResponse):
            yield {
                "url": response.url,
                "status": response.status,
                "error": f"Not a text page (Content-Type: {response.headers.get('Content-Type', b'').decode()})",
            }
            return
        if self.mode == "page":
            yield self.page_item(response)
        elif self.mode == "extract":
            yield self.extract_item(response)
        else:
            yield from self.crawl_page(response)

    def page_item(self, response: TextResponse) -> dict:
        links = []
        for href in response.css("a::attr(href)").getall():
            absolute = response.urljoin(href.strip())
            if absolute.startswith(("http://", "https://")) and absolute not in links:
                links.append(absolute)
            if len(links) >= MAX_LINKS:
                break
        text = clean_text(response)
        return {
            "url": response.url,
            "status": response.status,
            "title": page_title(response),
            "meta_description": response.css('meta[name="description"]::attr(content)').get(),
            "text": text[:MAX_TEXT_CHARS],
            "truncated": len(text) > MAX_TEXT_CHARS,
            "links": links,
        }

    def extract_item(self, response: TextResponse) -> dict:
        select = response.xpath if self.selector_type == "xpath" else response.css
        results = {}
        for name, selector in self.selectors.items():
            try:
                values = select(selector).getall()
            except ValueError as exc:
                results[name] = {"error": f"Invalid selector: {exc}"}
                continue
            results[name] = [" ".join(v.split()) for v in values][:MAX_LINKS]
        return {"url": response.url, "status": response.status, "results": results}

    def crawl_page(self, response: TextResponse):
        if response.status >= 400:
            yield {"url": response.url, "status": response.status, "error": f"HTTP {response.status}"}
            return
        yield {
            "url": response.url,
            "status": response.status,
            "title": page_title(response),
            "text_snippet": clean_text(response)[:SNIPPET_CHARS],
        }
        for href in response.css("a::attr(href)").getall():
            url = response.urljoin(href.strip()).split("#", 1)[0]
            if urlsplit(url).hostname != self.site:
                continue
            if self.url_pattern and not self.url_pattern.search(url):
                continue
            yield scrapy.Request(url, callback=self.parse, errback=self.on_error)

    def on_error(self, failure):
        request = failure.request
        # Errors on followed links during a crawl are noise; only report the start URL.
        if self.mode == "crawl" and request.url != self.start_url:
            return
        yield {"url": request.url, "error": failure.getErrorMessage() or repr(failure.value)}
