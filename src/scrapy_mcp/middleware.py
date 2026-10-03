"""Scrapy downloader middleware that re-checks every request, including redirects and followed links."""

from __future__ import annotations

from scrapy.exceptions import IgnoreRequest

from scrapy_mcp.safety import UnsafeURLError, check_url


class SafetyMiddleware:
    def process_request(self, request):
        try:
            check_url(request.url)
        except UnsafeURLError as exc:
            raise IgnoreRequest(f"Blocked unsafe URL {request.url}: {exc}") from exc
        return None
