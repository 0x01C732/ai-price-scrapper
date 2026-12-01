# AI Price Scraper (demo)

Scrapes product names, prices, discounts, stock status and ratings from **any** e-commerce
listing page, without writing CSS selectors for each store. Claude reads the page and
returns validated, structured data.

```
URL ─► fetch (robots.txt + rate limit) ─► clean HTML → compact text ─► Claude (structured output) ─► CSV / JSON
             └────────────── follows next_page_url found by Claude ◄──────────────┘
```

| File | What it does |
|---|---|
| `scraper/fetcher.py` | Polite HTTP: checks robots.txt, waits between requests, fixes mis-declared encodings |
| `scraper/cleaner.py` | Strips scripts/styles/nav, keeps links, image alt text, rating hints and JSON-LD. Pages shrink about 6–15x, so extraction costs less |
| `scraper/extractor.py` | Pydantic schema plus `client.beta.messages.parse(...)`. The API checks Claude's output against the schema |
| `scrape.py` | CLI: pagination, table output, CSV/JSON export |

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."      # from https://console.anthropic.com
```

## Run

```powershell
# Default demo: mystery books on books.toscrape.com (a site made for scraping practice)
.\.venv\Scripts\python scrape.py

# A different store layout, same code, 3 pages
.\.venv\Scripts\python scrape.py https://webscraper.io/test-sites/e-commerce/static/computers/laptops --pages 3

# See exactly what Claude would receive, no API call or key needed
.\.venv\Scripts\python scrape.py --dry-run
```

Results are saved to `output/prices.csv` and `output/prices.json`. Each row has
`name, price, currency, original_price, availability, rating, product_url, source_page, scraped_at`.

Options: `--pages N`, `--out path/prefix`, `--model`, `--effort low|medium|high`, `--delay SECONDS`.

## Notes

- **Model**: defaults to `claude-opus-5-5` at `low` effort, which is enough for extraction.
  Server-side refusal fallback is on, so a declined page is retried automatically on another model.
- **Cost**: a typical listing page is about 2–4k input tokens after cleaning. The token total is printed at the end of each run.
- **JavaScript-rendered stores** (prices loaded after page load) return empty listings with
  plain HTTP. Swap `Fetcher.get` for a headless browser (e.g. Playwright `page.content()`).
  The rest of the pipeline stays the same.
- **Be responsible**: the tool follows robots.txt by default. Check a store's terms of service
  before scraping it, keep request rates low, and prefer official product APIs or feeds when a store offers them.
