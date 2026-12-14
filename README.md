# token-radar

Memecoin screening + automated **paper-trading** bot from the terminal.
Built on public DexScreener data — no API key, no wallet, no private keys,
no real orders. Ever. It simulates trades so a strategy can earn (or lose)
a track record before real money is even discussed.

## Tools

### 1. One-shot health check

```bash
python3 token_radar.py <token_address>
python3 token_radar.py <token_address> --chain solana
```

Prints price, liquidity, 24h volume, FDV, and a 0-100 heuristic health
score (liquidity depth 40, 24h volume 30, transaction count 20,
buy pressure 10).

### 2. Paper-trading bot

```bash
python3 paper_bot.py --once                 # one scan + manage tick
python3 paper_bot.py --scan-only --once     # report candidates, open nothing
python3 paper_bot.py --chain solana --interval 60
python3 paper_bot.py --once --require-socials --min-liquidity 10000 --json
```

Each tick it:

1. Pulls fresh token profiles + boosts for the chain from DexScreener.
2. Screens candidates: liquidity ≥ $8k, FDV $15k–$2M, 1h volume ≥ $3k,
   1h txns ≥ 40, buy ratio ≥ 45%, liquidity/FDV ≥ 3%, age ≤ 72h,
   not already +300% in 1h (no chasing). All thresholds are flags.
3. Opens simulated positions ($50 each, max 5, $1,000 paper balance by
   default; one shot per token — no revenge re-entry).
4. Manages exits: sell 25% at +50%, 25% at 2x, 25% at 3x, trailing tail
   exits on -40% from peak, -35% stop-loss on the whole position.
5. Persists cash, positions, and events to `paper_state.json`.

## Honest limitations

DexScreener cannot see bundle/cluster share, Top-10 holder concentration,
dev-wallet history, or mint/freeze authority — the checks that actually
catch most rug/scam launches. This bot is a screening and discipline
trainer, not a safety oracle. Cross-check holders/bundles/dev (GMGN,
pump.fun audit, RugCheck, Bubblemaps) before risking real money anywhere.
Scores and exit parameters are heuristics under test, not financial advice.

## Tests

```bash
python3 -m unittest test_paper_bot -v
```

## License

MIT
