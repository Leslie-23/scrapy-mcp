import pytest
from mcp import Client

from scrapy_mcp.server import WIDGET_URI, mcp


async def test_lists_tools_bound_to_widget():
    async with Client(mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == {"scrape_page", "extract", "crawl_site"}
        for tool in tools.values():
            assert tool.meta["ui"]["resourceUri"] == WIDGET_URI
            assert tool.annotations.read_only_hint is True

        resource = await client.read_resource(WIDGET_URI)
        [content] = resource.contents
        assert content.mime_type == "text/html;profile=mcp-app"
        assert "ui/initialize" in content.text


@pytest.mark.usefixtures("allow_private")
async def test_scrape_page_tool(site_url):
    async with Client(mcp) as client:
        result = await client.call_tool("scrape_page", {"url": f"{site_url}/"})
    assert not result.is_error
    assert result.structured_content["kind"] == "page"
    assert result.structured_content["title"] == "Test Home"
    assert "Hello from the test site." in result.content[0].text


@pytest.mark.usefixtures("allow_private")
async def test_extract_tool(site_url):
    async with Client(mcp) as client:
        result = await client.call_tool(
            "extract", {"url": f"{site_url}/", "selectors": {"prices": ".price::text"}}
        )
    assert not result.is_error
    assert result.structured_content["results"] == {"prices": ["$10", "$20"]}


@pytest.mark.usefixtures("allow_private")
async def test_crawl_site_tool(site_url):
    async with Client(mcp) as client:
        result = await client.call_tool("crawl_site", {"url": f"{site_url}/", "max_pages": 3, "max_depth": 1})
    assert not result.is_error
    data = result.structured_content
    assert data["kind"] == "crawl"
    assert 1 <= len(data["pages"]) <= 3


@pytest.mark.usefixtures("allow_private")
async def test_crawl_site_rejects_bad_regex(site_url):
    async with Client(mcp) as client:
        result = await client.call_tool("crawl_site", {"url": f"{site_url}/", "url_pattern": "("})
    assert result.is_error
    assert "Invalid url_pattern" in result.content[0].text


async def test_tools_reject_private_urls():
    async with Client(mcp) as client:
        for name, args in [
            ("scrape_page", {}),
            ("extract", {"selectors": {"x": "a"}}),
            ("crawl_site", {}),
        ]:
            result = await client.call_tool(name, {"url": "http://169.254.169.254/", **args})
            assert result.is_error
            assert "non-public" in result.content[0].text


async def test_input_validation():
    async with Client(mcp) as client:
        result = await client.call_tool("crawl_site", {"url": "https://example.com/", "max_pages": 500})
    assert result.is_error
