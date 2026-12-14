#!/usr/bin/env python3
"""token-radar: quick memecoin health check via DexScreener public API.

Usage: python3 token_radar.py <token_address> [--chain solana]
No API key required. Read-only; never trades.
"""
import argparse, json, sys, urllib.request

API = "https://api.dexscreener.com/latest/dex/tokens/{addr}"

def fetch(addr):
    req = urllib.request.Request(API.format(addr=addr),
                                 headers={"User-Agent": "token-radar/1.0.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)

def score(pair):
    """Heuristic 0-100 health score from liquidity, volume, age, txns."""
    liq = (pair.get("liquidity") or {}).get("usd") or 0
    vol = (pair.get("volume") or {}).get("h24") or 0
    txns = (pair.get("txns") or {}).get("h24") or {}
    buys, sells = txns.get("buys", 0), txns.get("sells", 0)
    s = 0
    s += min(liq / 50000, 1) * 40          # liquidity depth
    s += min(vol / 100000, 1) * 30         # real trading activity
    s += min((buys + sells) / 1000, 1) * 20
    if buys + sells:
        s += (buys / (buys + sells)) * 10  # buy pressure
    return round(s, 1)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("address")
    ap.add_argument("--chain", default=None, help="filter by chainId, e.g. solana")
    args = ap.parse_args()
    data = fetch(args.address)
    pairs = data.get("pairs") or []
    if args.chain:
        pairs = [p for p in pairs if p.get("chainId") == args.chain]
    if not pairs:
        print("No pairs found. Check the address / chain.")
        return 1
    pairs.sort(key=lambda p: (p.get("liquidity") or {}).get("usd") or 0, reverse=True)
    p = pairs[0]
    base = p.get("baseToken") or {}
    print(f"{base.get('symbol')} ({base.get('name')}) on {p.get('chainId')} / {p.get('dexId')}")
    print(f"price USD : {p.get('priceUsd')}")
    print(f"liquidity : ${(p.get('liquidity') or {}).get('usd')}")
    print(f"volume 24h: ${(p.get('volume') or {}).get('h24')}")
    print(f"fdv       : ${p.get('fdv')}")
    print(f"health    : {score(p)}/100 (heuristic, not financial advice)")
    print(f"url       : {p.get('url')}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
