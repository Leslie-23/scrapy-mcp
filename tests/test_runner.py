import json

import pytest

from scrapy_mcp.runner import run_spider


@pytest.mark.usefixtures("allow_private")
async def test_page_mode(site_url):
    [page] = await run_spider("page", f"{site_url}/")
    assert page["status"] == 200
    assert page["title"] == "Test Home"
    assert page["meta_description"] == "A tiny test site"
    assert "Hello from the test site." in page["text"]
    assert "notText" not in page["text"]
    assert f"{site_url}/a.html" in page["links"]
    assert "https://example.com/" in page["links"]


@pytest.mark.usefixtures("allow_private")
async def test_extract_css_and_xpath(site_url):
    [css] = await run_spider(
        "extract",
        f"{site_url}/",
        selectors=json.dumps({"prices": ".price::text", "items": "li.item a::text"}),
        selector_type="css",
    )
    assert css["results"] == {"prices": ["$10", "$20"], "items": ["Page A", "Page B", "External"]}

    [xp] = await run_spider(
        "extract",
        f"{site_url}/",
        selectors=json.dumps({"heading": "//h1/text()", "bad": "//*["}),
        selector_type="xpath",
    )
    assert xp["results"]["heading"] == ["Welcome"]
    assert "error" in xp["results"]["bad"]


@pytest.mark.usefixtures("allow_private")
async def test_crawl_respects_depth_and_host(site_url):
    pages = await run_spider("crawl", f"{site_url}/", max_pages=10, max_depth=1, timeout=60)
    titles = {p["title"] for p in pages}
    assert titles == {"Test Home", "Page A", "Page B"}  # Page C is depth 2; example.com is off-site


@pytest.mark.usefixtures("allow_private")
async def test_crawl_url_pattern_and_page_limit(site_url):
    pages = await run_spider("crawl", f"{site_url}/", max_pages=10, max_depth=2, url_pattern=r"/a\.html", timeout=60)
    assert {p["title"] for p in pages} == {"Test Home", "Page A"}

    pages = await run_spider("crawl", f"{site_url}/", max_pages=2, max_depth=2, timeout=60)
    assert len(pages) <= 2


@pytest.mark.usefixtures("allow_private")
async def test_missing_page_reports_status(site_url):
    [page] = await run_spider("page", f"{site_url}/nope.html")
    assert page["status"] == 404


async def test_spider_blocks_private_targets(site_url):
    # Without the escape hatch, the in-spider middleware refuses the request.
    [item] = await run_spider("page", f"{site_url}/")
    assert "Blocked unsafe URL" in item["error"]
