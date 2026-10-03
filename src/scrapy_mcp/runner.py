"""Run the generic spider in a subprocess and collect its items.

A subprocess per call keeps Scrapy's Twisted reactor out of the server's asyncio loop,
and lets a hung or crashed crawl be killed without taking the server down.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

SPIDER_PATH = Path(__file__).parent / "spiders" / "generic.py"
USER_AGENT = os.environ.get(
    "SCRAPY_MCP_USER_AGENT",
    "scrapy-mcp/0.1 (+https://github.com/scrapy/scrapy; ChatGPT app)",
)
MAX_CONCURRENT_RUNS = int(os.environ.get("SCRAPY_MCP_MAX_CONCURRENT", "2"))

_semaphore = asyncio.Semaphore(MAX_CONCURRENT_RUNS)


class CrawlError(RuntimeError):
    """The spider process failed or timed out."""


def _settings(mode: str, max_pages: int, max_depth: int) -> dict[str, Any]:
    return {
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": USER_AGENT,
        "DOWNLOAD_TIMEOUT": 15,
        "DOWNLOAD_MAXSIZE": 5 * 1024 * 1024,
        "DOWNLOAD_WARNSIZE": 0,
        "CLOSESPIDER_PAGECOUNT": max_pages,
        "CLOSESPIDER_ITEMCOUNT": max_pages,
        "DEPTH_LIMIT": max_depth,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        # Single-page fetches need no throttling; crawls back off politely from a short start delay.
        "AUTOTHROTTLE_ENABLED": mode == "crawl",
        "AUTOTHROTTLE_START_DELAY": 0.5,
        "AUTOTHROTTLE_MAX_DELAY": 5,
        "HTTPERROR_ALLOW_ALL": True,
        "LOG_LEVEL": "WARNING",
        "TELNETCONSOLE_ENABLED": False,
    }


async def run_spider(
    mode: str,
    url: str,
    *,
    max_pages: int = 1,
    max_depth: int = 0,
    timeout: float = 30,
    **spider_args: str,
) -> list[dict[str, Any]]:
    """Run the spider in `mode` against `url` and return the scraped items."""
    async with _semaphore:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "items.jsonl"
            cmd = [sys.executable, "-m", "scrapy", "runspider", str(SPIDER_PATH), "-O", str(out)]
            for key, value in {"mode": mode, "url": url, **spider_args}.items():
                cmd += ["-a", f"{key}={value}"]
            for key, value in _settings(mode, max_pages, max_depth).items():
                cmd += ["-s", f"{key}={value}"]

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=tmp,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(proc.communicate(), timeout)
            except TimeoutError:
                proc.kill()
                await proc.wait()
                raise CrawlError(f"Scraping {url} timed out after {timeout:.0f}s") from None

            items = []
            if out.exists():
                with out.open(encoding="utf-8") as f:
                    items = [json.loads(line) for line in f if line.strip()]
            if proc.returncode != 0 and not items:
                tail = stderr.decode(errors="replace").strip().splitlines()[-5:]
                raise CrawlError(f"Scrapy exited with code {proc.returncode}: " + " | ".join(tail))
            return items[:max_pages]
