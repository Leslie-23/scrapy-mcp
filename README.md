# scrapy-mcp

Scrapy web-scraping tools for ChatGPT, served as a remote **MCP server** with an
**MCP Apps** widget that shows results inside ChatGPT.

| Tool | What it does |
|---|---|
| `scrape_page(url)` | Title, meta description, readable text (≤20k chars) and links of one page |
| `extract(url, selectors, selector_type="css")` | Values matched by named CSS or XPath selectors |
| `crawl_site(url, max_pages=10, max_depth=2, url_pattern=None)` | Same-host crawl; title and snippet per page (≤50 pages, depth ≤3) |

Each tool call runs `scrapy runspider` in a subprocess (`src/scrapy_mcp/spiders/generic.py`),
so Scrapy's Twisted reactor never touches the server's event loop and a stuck crawl is
killed after 30s (90s for crawls).

## Safety

- `robots.txt` is obeyed; responses are capped at 5 MB.
- Only `http`/`https` on ports 80/443. Hosts that resolve to private, loopback,
  link-local or cloud-metadata addresses are refused, both before the crawl starts and
  for every redirect and followed link (`SafetyMiddleware`).
- At most `SCRAPY_MCP_MAX_CONCURRENT` (default 2) crawls run at once.
- Set `MCP_AUTH_TOKEN` to serve the endpoint at `/mcp/<token>` instead of `/mcp`. Anyone
  with the URL can use the server, so keep it secret. The access log is disabled when a
  token is set, so the token does not end up in logs.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest                    # 36 tests, ~15s
.venv/bin/scrapy-mcp                # http://localhost:8000/mcp
```

Inspect it with the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector   # transport: Streamable HTTP, URL: http://localhost:8000/mcp
```

To try it in ChatGPT before deploying, expose it over HTTPS with a tunnel
(`brew install cloudflared && cloudflared tunnel --url http://localhost:8000`) and use
`https://<tunnel-host>/mcp`.

## Deploy to Render

1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, pick the repo. `render.yaml` creates a Docker web
   service with a health check on `/healthz` and a generated `MCP_AUTH_TOKEN`.
3. Copy the token from the service's **Environment** tab. Your endpoint is
   `https://<service>.onrender.com/mcp/<token>`.

The free plan sleeps after inactivity. The first call after a sleep can take ~30–60s and
may time out in ChatGPT. Retry, or use a paid instance.

## Connect to ChatGPT

1. ChatGPT → **Settings → Apps & Connectors → Advanced settings**, turn on **Developer mode**.
2. **Create** a new app/connector, paste the endpoint URL from above, choose **No authentication**.
3. In a chat, enable the app and ask e.g. *"Scrape https://quotes.toscrape.com and list the authors"*.

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `PORT` / `HOST` | `8000` / `0.0.0.0` | Listen address |
| `MCP_AUTH_TOKEN` | unset | Secret path segment for the endpoint |
| `SCRAPY_MCP_MAX_CONCURRENT` | `2` | Concurrent crawl subprocesses |
| `SCRAPY_MCP_USER_AGENT` | `scrapy-mcp/0.1 (...)` | User-Agent sent to sites |
| `SCRAPY_MCP_ALLOW_PRIVATE` | unset | `1` disables the private-address guard. Tests and local dev only. |

## Layout

```
src/scrapy_mcp/
  server.py            MCP server, tools, widget resource, /healthz
  runner.py            runs the spider in a subprocess with limits
  safety.py            URL / SSRF checks
  middleware.py        re-checks every request inside Scrapy
  spiders/generic.py   the spider (page / extract / crawl modes)
  widget/results.html  MCP Apps widget rendered in ChatGPT
```
