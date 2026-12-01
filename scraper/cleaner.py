"""Turn raw HTML into compact, LLM-friendly text.

Raw e-commerce HTML is mostly scripts, styles, SVGs and tracking markup. Stripping that
(and keeping links + images as short markdown-ish tokens) usually cuts the size 10-20x,
which makes the AI extraction cheaper and more accurate.
"""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment

NOISE_TAGS = ["script", "style", "noscript", "svg", "iframe", "template", "head", "button", "select"]
BLOCK_TAGS = {"p", "div", "li", "tr", "article", "section", "h1", "h2", "h3", "h4", "h5", "h6", "br", "ul", "ol", "table"}


def extract_json_ld(soup: BeautifulSoup) -> list[dict]:
    """Structured product data many stores embed for SEO — a strong hint for the model."""
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if isinstance(item, dict) and item.get("@type") in ("Product", "ItemList", "Offer", "AggregateOffer"):
                out.append(item)
    return out


def clean_html(html: str, base_url: str, max_chars: int = 120_000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join(soup.title.get_text().split()) if soup.title else ""
    json_ld = extract_json_ld(soup)

    for tag in soup.find_all(NOISE_TAGS):
        tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup.find_all(["header", "footer", "nav"]):
        # Keep pagination even if it lives in a nav/footer.
        if not tag.find(string=re.compile(r"next|›|»|page", re.I)):
            tag.decompose()

    # Ratings are often visual only (CSS classes like "star-rating Four", or aria-labels).
    for tag in soup.find_all(True):
        if getattr(tag, "decomposed", False) or tag.get_text(strip=True):
            continue
        hint = " ".join([*tag.get("class", []), tag.get("aria-label", ""), str(tag.get("data-rating", ""))]).strip()
        if re.search(r"rating|stars?\b", hint, re.I):
            tag.replace_with(f" (rating: {hint}) ")  # also drops child icons so they aren't double-counted

    # Inline links and images as compact tokens so the model can return product/next-page URLs.
    for a in soup.find_all("a", href=True):
        text = a.get_text(" ", strip=True)
        extra = " ".join(filter(None, [a.get("aria-label", ""), " ".join(a.get("rel", [])), a.get("title", "")]))
        if extra and extra not in text:
            text = f"{text} {extra}".strip()  # e.g. "› Next » next" for icon-only pagination arrows
        a.replace_with(f" [{text}]({urljoin(base_url, a['href'])}) " if text else " ")
    for img in soup.find_all("img"):
        alt = img.get("alt", "").strip()
        img.replace_with(f" (img: {alt}) " if alt else " ")
    for tag in soup.find_all(BLOCK_TAGS):
        tag.insert_before("\n")

    text = soup.get_text(" ")
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    # Collapse runs of identical icon lines: 4x "(rating: ws-icon-star)" -> "(rating: ws-icon-star) x4"
    text = re.sub(r"^(\(rating: [^\n]*\))(?:\n\1)+$",
                  lambda m: f"{m.group(1)} x{m.group(0).count(chr(10)) + 1}", text, flags=re.M)

    parts = [f"PAGE TITLE: {title}", f"PAGE URL: {base_url}"]
    if json_ld:
        parts.append("EMBEDDED JSON-LD PRODUCT DATA:\n" + json.dumps(json_ld, ensure_ascii=False)[:20_000])
    parts.append("PAGE CONTENT:\n" + text)
    result = "\n\n".join(parts)
    if len(result) > max_chars:
        # Very large pages: we cut here rather than silently — the CLI reports it.
        result = result[:max_chars] + "\n\n[...page truncated...]"
    return result
