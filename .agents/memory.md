# Continuous Memory Log

*No entries yet. Add complex bugs, workarounds, and architectural decisions here.*

## 2026-06-19: False Positive Due to Foil Cards
**Bug**: The bot reported new games like *Atomfall* as highly profitable. This happened because the Steam Market API search (`category_753_item_class[]: tag_item_class_2`) returned both normal and "Foil" trading cards. A single Foil card listed at a huge price (e.g. $100) drastically inflated the calculated `average_card_price` across the 10 results.
**Solution**: Appended `"category_753_cardborder[]": "tag_cardborder_0"` to the `marketFetcher.py` parameters to strictly exclude Foil cards from the market search, yielding a much more accurate average price.

## 2026-12-17: Steam search no longer lists bundles, Market endpoint unreliable
**Bug**: `search/?category1=996` now returns plain apps (the filter is ignored) so the "bundles" list was actually free-to-play games, all skipped for having no price. Bundle rows only show up incidentally as `Sub_<id>` item keys (`data-ds-itemkey`).
**Solution**: scrape `search/results/?...&infinite=1` (JSON with `results_html`), sorted `Price_ASC` + `specials=1`, paginate, and classify rows by `data-ds-itemkey` (`App_`/`Sub_`/`Bundle_`). Keep only packages with >= 2 apps as bundles.
**Market**: `steamcommunity.com/market/search/render/` returned 404/429 from a home IP during tests. `MarketFetcher` now retries with backoff, returns `None` on failure (never cached, never treated as "no cards") and trips a circuit breaker after 5 consecutive failures (Discord alert). Verify it from the VPS.

