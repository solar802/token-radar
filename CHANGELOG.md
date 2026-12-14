# Changelog

## v1.0.0 — 2026-12-15

First public release.

- `token_radar.py` — one-shot memecoin health check for a token address
  (price, liquidity, 24h volume, FDV, heuristic health score) via the
  public DexScreener API. No API key, read-only.
- `paper_bot.py` — automated **paper-trading** bot:
  - scans fresh DexScreener token profiles + boosts on a chain,
  - screens candidates by liquidity, FDV range, 1h volume/txns,
    buy ratio, liquidity/FDV ratio, age, socials, and anti-chase cap,
  - opens simulated positions (one shot per token, no re-entry),
  - manages exits with a laddered take-profit (+50% / 2x / 3x sell 25%
    each), -35% stop-loss, and a -40% trailing tail,
  - persists cash/positions/events to a local JSON state file,
  - `--once`, `--scan-only`, `--json`, configurable filters/balance.
  - No wallet, no private keys, no signing, no real orders — by design.
- `test_paper_bot.py` — unit tests for exit rules and screening.
