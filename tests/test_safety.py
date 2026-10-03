import pytest

from scrapy_mcp.safety import UnsafeURLError, check_url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://",
        "http://user:pass@example.com/",
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://172.16.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fe80::1]/",
        "http://example.com:22/",
        "http://example.com:99999/",
        "http://does-not-exist.invalid/",
    ],
)
def test_rejects_unsafe_urls(url):
    with pytest.raises(UnsafeURLError):
        check_url(url)


@pytest.mark.parametrize(
    "url",
    ["https://example.com/", "http://example.com/path?q=1", "https://example.com:443/"],
)
def test_accepts_public_urls(url):
    assert check_url(url) == url


def test_allow_private_escape_hatch(monkeypatch):
    monkeypatch.setenv("SCRAPY_MCP_ALLOW_PRIVATE", "1")
    assert check_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000/"
    with pytest.raises(UnsafeURLError):
        check_url("file:///etc/passwd")
