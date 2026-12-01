"""AI extraction: Claude reads the cleaned page and returns validated product/price data.

No CSS selectors are written per store — the same code works on any listing layout.
"""

from __future__ import annotations

from typing import Literal, Optional

import anthropic
from pydantic import BaseModel, Field

DEFAULT_MODEL = "claude-opus-5-5"


class Product(BaseModel):
    name: str = Field(description="Product name exactly as shown")
    price: Optional[float] = Field(description="Current selling price as a number, no currency symbol")
    currency: Optional[str] = Field(description="ISO 4217 code, e.g. USD, GBP, EUR")
    original_price: Optional[float] = Field(description="Pre-discount / list price if a sale is shown, else null")
    availability: Literal["in_stock", "out_of_stock", "limited", "unknown"]
    rating: Optional[float] = Field(description="Rating normalised to 0-5, else null")
    product_url: Optional[str] = Field(description="Absolute URL to the product page, else null")


class PageExtraction(BaseModel):
    products: list[Product]
    next_page_url: Optional[str] = Field(description="Absolute URL of the next listing page, else null")


SYSTEM_PROMPT = """You extract product pricing data from e-commerce pages for a price-monitoring tool.

The page has been converted to plain text; links appear as [text](url) and images as (img: alt).
Return every distinct product listed on the page with its current price. Rules:
- price is the price a customer pays now. If both a struck-through and a sale price appear, the
  higher one is original_price and the lower one is price.
- Infer currency from the symbol (£ -> GBP, $ -> USD unless the site is clearly another dollar
  region, € -> EUR). Use null when it cannot be determined.
- Ratings shown as words ("Three") or stars should be converted to a 0-5 number.
- Ignore ads, "recently viewed" or recommendation carousels unrelated to the main listing.
- Never invent values: use null (or "unknown" for availability) when the page does not show them.
- next_page_url is the pagination link to the following page of the same listing, if any."""


class AIExtractor:
    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "low"):
        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def extract(self, page_text: str) -> PageExtraction:
        kwargs = {}
        if self.model in ("claude-opus-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5", "claude-sonnet-5-5"):
            # If a safety classifier declines, the API retries on a fallback model in the same call.
            kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            output_config={"effort": self.effort},
            output_format=PageExtraction,
            messages=[{"role": "user", "content": page_text}],
            **kwargs,
        )
        self.usage["input_tokens"] += response.usage.input_tokens
        self.usage["output_tokens"] += response.usage.output_tokens

        if response.stop_reason == "refusal":
            raise RuntimeError("Claude declined to process this page.")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("Output was cut off (too many products on one page). Try a page with fewer items.")
        return response.parsed_output
