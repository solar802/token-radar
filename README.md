# token-radar

Quick memecoin health check from the terminal. Given a token address, it
pulls public DexScreener data (no API key) and prints price, liquidity,
24h volume, FDV, and a simple heuristic health score.

Read-only tool. It never trades, never touches wallets or keys.

## Usage

```bash
python3 token_radar.py <token_address>
python3 token_radar.py <token_address> --chain solana
```

## Health score

0-100 heuristic: liquidity depth (40), 24h volume (30), transaction
count (20), buy pressure (10). It is a screening aid, not financial advice.
Low liquidity + high FDV is the classic rug shape; always cross-check
holder distribution and bundle/cluster data before buying anything.

## License

MIT
