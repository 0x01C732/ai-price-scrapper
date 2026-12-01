"""AI price scraper demo.

Examples:
    python scrape.py                                   # default demo store, 2 pages
    python scrape.py https://webscraper.io/test-sites/e-commerce/static/computers/laptops --pages 3
    python scrape.py <url> --dry-run                   # show what would be sent to Claude, no API call
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.table import Table

from scraper.cleaner import clean_html
from scraper.fetcher import Fetcher

DEMO_URL = "https://books.toscrape.com/catalogue/category/books/mystery_3/index.html"
console = Console()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Scrape product prices from any e-commerce listing page using Claude.")
    p.add_argument("url", nargs="?", default=DEMO_URL, help="Listing / category page URL")
    p.add_argument("--pages", type=int, default=2, help="Max listing pages to follow (default 2)")
    p.add_argument("--out", default="output/prices", help="Output path prefix; writes .csv and .json")
    p.add_argument("--model", default="claude-opus-5-5")
    p.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--delay", type=float, default=1.0, help="Seconds between requests")
    p.add_argument("--ignore-robots", action="store_true", help="Skip robots.txt check (only for sites you own)")
    p.add_argument("--dry-run", action="store_true", help="Fetch + clean only; print the text Claude would see")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    fetcher = Fetcher(delay=args.delay, respect_robots=not args.ignore_robots)
    extractor = None
    if not args.dry_run:
        from scraper.extractor import AIExtractor
        extractor = AIExtractor(model=args.model, effort=args.effort)

    rows: list[dict] = []
    url, seen = args.url, set()
    scraped_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    try:
        for page in range(1, args.pages + 1):
            if not url or url in seen:
                break
            seen.add(url)
            with console.status(f"[bold]Page {page}[/]: fetching {url}"):
                html = fetcher.get(url)
            text = clean_html(html, url)
            console.print(f"Page {page}: {len(html):,} chars of HTML -> {len(text):,} chars cleaned")
            if text.endswith("[...page truncated...]"):
                console.print("[yellow]  Page was very large and was truncated before extraction.[/]")

            if args.dry_run:
                console.rule(f"Cleaned text for page {page} (first 3,000 chars)")
                console.print(text[:3000], markup=False, highlight=False)
                break

            with console.status(f"[bold]Page {page}[/]: Claude is extracting products..."):
                result = extractor.extract(text)
            console.print(f"  found [green]{len(result.products)}[/] products")
            for prod in result.products:
                rows.append({**prod.model_dump(), "source_page": url, "scraped_at": scraped_at})
            url = result.next_page_url
    except PermissionError as e:
        console.print(f"[red]{e}[/]")
        return 1
    finally:
        fetcher.close()

    if args.dry_run:
        return 0
    if not rows:
        console.print("[yellow]No products found.[/]")
        return 1

    show_table(rows)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out.with_suffix(".csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    out.with_suffix(".json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    u = extractor.usage
    console.print(f"\nSaved {len(rows)} products to [bold]{out.with_suffix('.csv')}[/] and [bold]{out.with_suffix('.json')}[/]")
    console.print(f"Tokens used: {u['input_tokens']:,} in / {u['output_tokens']:,} out")
    return 0


def show_table(rows: list[dict]) -> None:
    table = Table(title="Scraped prices", show_lines=False)
    for col in ("Product", "Price", "Was", "Stock", "Rating"):
        table.add_column(col, overflow="fold")
    for r in rows:
        cur = r["currency"] or ""
        price = f"{r['price']:.2f} {cur}" if r["price"] is not None else "-"
        was = f"{r['original_price']:.2f}" if r["original_price"] is not None else ""
        rating = f"{r['rating']:.1f}" if r["rating"] is not None else ""
        table.add_row(r["name"][:60], price, was, r["availability"], rating)
    console.print(table)


def run() -> int:
    import anthropic
    import httpx

    try:
        return main()
    except KeyboardInterrupt:
        return 130
    except anthropic.AuthenticationError:
        console.print("[red]Claude API key is invalid.[/] Check ANTHROPIC_API_KEY.")
    except anthropic.RateLimitError:
        console.print("[red]Rate limited by the Claude API.[/] Wait a moment, or lower --pages.")
    except anthropic.APIStatusError as e:
        console.print(f"[red]Claude API error {e.status_code}:[/] {e.message}")
    except anthropic.APIConnectionError:
        console.print("[red]Could not reach the Claude API.[/] Check your network connection.")
    except httpx.HTTPStatusError as e:
        console.print(f"[red]Store returned HTTP {e.response.status_code}[/] for {e.request.url}")
    except httpx.HTTPError as e:
        console.print(f"[red]Failed to fetch page:[/] {e}")
    except (TypeError, RuntimeError) as e:
        if "api_key" in str(e) or "authentication" in str(e).lower():
            console.print("[red]No Claude credentials found.[/] Set ANTHROPIC_API_KEY (see README), "
                          "or try --dry-run to test fetching without the API.")
        else:
            console.print(f"[red]{e}[/]")
    return 1


if __name__ == "__main__":
    sys.exit(run())
