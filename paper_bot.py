#!/usr/bin/env python3
"""token-radar paper-trading bot (simulation only).

Scans fresh DexScreener token profiles/boosts, applies configurable
screening filters, opens *simulated* positions, and manages them with a
laddered take-profit / stop-loss / trailing-tail rule set.

Safety by design:
  - No wallet, no private key, no signing, no order placement code at all.
  - Public DexScreener data only; no API key required.
  - State is a local JSON file you can inspect or delete.

This is a research / backtesting aid, not financial advice. DexScreener
cannot see bundle/cluster share, Top-10 holders, or dev history; cross-check
those (e.g. GMGN / pump.fun audit) before risking real money anywhere.

Examples:
  python3 paper_bot.py --once
  python3 paper_bot.py --chain solana --interval 60
  python3 paper_bot.py --once --min-liquidity 10000 --require-socials --json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

API = "https://api.dexscreener.com"
UA = {"User-Agent": "token-radar-paper-bot/1.0.0"}


def fetch_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


# ---------------------------------------------------------------- screening
@dataclass
class Filters:
    chain: str = "solana"
    min_liquidity: float = 8_000
    min_fdv: float = 15_000
    max_fdv: float = 2_000_000
    min_volume_h1: float = 3_000
    min_txns_h1: int = 40
    min_buy_ratio_h1: float = 0.45
    min_liq_fdv_ratio: float = 0.03
    max_age_hours: float = 72
    require_socials: bool = False
    max_price_change_h1: float = 300  # already vertical = chasing


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def pair_metrics(pair: dict, profile: dict | None = None) -> dict:
    liq = _num((pair.get("liquidity") or {}).get("usd"))
    fdv = _num(pair.get("fdv") or pair.get("marketCap"))
    vol_h1 = _num((pair.get("volume") or {}).get("h1"))
    tx = (pair.get("txns") or {}).get("h1") or {}
    buys, sells = int(tx.get("buys") or 0), int(tx.get("sells") or 0)
    created = pair.get("pairCreatedAt")  # ms epoch
    age_h = None
    if created:
        age_h = max(0.0, (time.time() * 1000 - created) / 3_600_000)
    info = pair.get("info") or {}
    socials = [s.get("url") for s in (info.get("socials") or []) if s.get("url")]
    websites = [w.get("url") for w in (info.get("websites") or []) if w.get("url")]
    if profile:
        for link in profile.get("links") or []:
            if link.get("url"):
                (socials if link.get("type") else websites).append(link["url"])
    base = pair.get("baseToken") or {}
    return {
        "chain": pair.get("chainId"),
        "dex": pair.get("dexId"),
        "symbol": base.get("symbol"),
        "name": base.get("name"),
        "address": base.get("address"),
        "pair_address": pair.get("pairAddress"),
        "price_usd": _num(pair.get("priceUsd")),
        "liquidity_usd": liq,
        "fdv": fdv,
        "market_cap": _num(pair.get("marketCap")),
        "volume_h1": vol_h1,
        "volume_h24": _num((pair.get("volume") or {}).get("h24")),
        "buys_h1": buys,
        "sells_h1": sells,
        "buy_ratio_h1": buys / (buys + sells) if buys + sells else 0.0,
        "price_change_h1": _num((pair.get("priceChange") or {}).get("h1")),
        "age_hours": age_h,
        "liq_fdv_ratio": liq / fdv if fdv else 0.0,
        "socials": sorted(set(socials)),
        "websites": sorted(set(websites)),
        "url": pair.get("url"),
    }


def evaluate(m: dict, f: Filters) -> tuple[bool, list[str], float]:
    """Return (passes, rejection reasons, 0-100 screening score)."""
    reasons: list[str] = []
    if m["chain"] != f.chain:
        reasons.append(f"chain {m['chain']} != {f.chain}")
    if m["liquidity_usd"] < f.min_liquidity:
        reasons.append(f"liquidity ${m['liquidity_usd']:,.0f} < ${f.min_liquidity:,.0f}")
    if not (f.min_fdv <= m["fdv"] <= f.max_fdv):
        reasons.append(f"fdv ${m['fdv']:,.0f} outside ${f.min_fdv:,.0f}-${f.max_fdv:,.0f}")
    if m["volume_h1"] < f.min_volume_h1:
        reasons.append(f"volume h1 ${m['volume_h1']:,.0f} < ${f.min_volume_h1:,.0f}")
    if m["buys_h1"] + m["sells_h1"] < f.min_txns_h1:
        reasons.append(f"txns h1 {m['buys_h1'] + m['sells_h1']} < {f.min_txns_h1}")
    if m["buy_ratio_h1"] < f.min_buy_ratio_h1:
        reasons.append(f"buy ratio h1 {m['buy_ratio_h1']:.2f} < {f.min_buy_ratio_h1}")
    if m["liq_fdv_ratio"] < f.min_liq_fdv_ratio:
        reasons.append(f"liq/fdv {m['liq_fdv_ratio']:.3f} < {f.min_liq_fdv_ratio}")
    if m["age_hours"] is not None and m["age_hours"] > f.max_age_hours:
        reasons.append(f"age {m['age_hours']:.1f}h > {f.max_age_hours}h")
    if m["price_change_h1"] > f.max_price_change_h1:
        reasons.append(f"already +{m['price_change_h1']:.0f}% in 1h (chasing)")
    if f.require_socials and not (m["socials"] or m["websites"]):
        reasons.append("no socials/website")
    if m["price_usd"] <= 0:
        reasons.append("no price")

    score = 0.0
    score += min(m["liquidity_usd"] / 50_000, 1) * 30
    score += min(m["volume_h1"] / 25_000, 1) * 25
    score += min((m["buys_h1"] + m["sells_h1"]) / 300, 1) * 20
    score += m["buy_ratio_h1"] * 15
    score += 10 if (m["socials"] or m["websites"]) else 0
    return (not reasons), reasons, round(score, 1)


def scan_candidates(f: Filters) -> list[dict]:
    """Latest profiles + boosts -> best pair per token -> screened list."""
    profiles: dict[str, dict] = {}
    for path in ("token-profiles/latest/v1", "token-boosts/latest/v1"):
        try:
            for item in fetch_json(f"{API}/{path}") or []:
                if item.get("chainId") == f.chain and item.get("tokenAddress"):
                    profiles.setdefault(item["tokenAddress"], item)
        except Exception as e:  # one feed down should not kill the scan
            print(f"[warn] {path}: {e}", file=sys.stderr)
    addrs = list(profiles)[:30]  # tokens endpoint accepts up to 30
    if not addrs:
        return []
    pairs = fetch_json(f"{API}/tokens/v1/{f.chain}/" + ",".join(addrs)) or []
    best: dict[str, dict] = {}
    for pair in pairs:
        addr = (pair.get("baseToken") or {}).get("address")
        if not addr:
            continue
        liq = _num((pair.get("liquidity") or {}).get("usd"))
        if addr not in best or liq > _num((best[addr].get("liquidity") or {}).get("usd")):
            best[addr] = pair
    out = []
    for addr, pair in best.items():
        m = pair_metrics(pair, profiles.get(addr))
        ok, reasons, score = evaluate(m, f)
        m.update({"passes": ok, "reasons": reasons, "score": score})
        out.append(m)
    return sorted(out, key=lambda x: x["score"], reverse=True)


# ---------------------------------------------------------------- positions
@dataclass
class Position:
    address: str
    symbol: str
    chain: str
    entry_price: float
    entry_time: float
    cost_usd: float
    remaining_frac: float = 1.0
    peak_price: float = 0.0
    realized_usd: float = 0.0
    tp_done: list = field(default_factory=list)
    closed: bool = False
    close_reason: str = ""
    url: str = ""

    def __post_init__(self):
        if not self.peak_price:
            self.peak_price = self.entry_price


# Laddered exits (experimental defaults from paper-trading review, tune them):
TP_LADDER = [(1.5, 0.25), (2.0, 0.25), (3.0, 0.25)]  # +50%/2x/3x sell 25% of original
STOP_LOSS = 0.65        # -35%
TAIL_TRAIL = 0.60       # final tail exits on -40% from peak


def update_position(pos: Position, price: float) -> list[dict]:
    """Advance one position to `price`; return simulated sell events."""
    events: list[dict] = []
    if pos.closed or price <= 0:
        return events
    pos.peak_price = max(pos.peak_price, price)
    mult = price / pos.entry_price

    def sell(frac_of_original: float, reason: str):
        frac = min(frac_of_original, pos.remaining_frac)
        if frac <= 0:
            return
        proceeds = pos.cost_usd * frac * mult
        pos.realized_usd += proceeds
        pos.remaining_frac = round(pos.remaining_frac - frac, 10)
        events.append({
            "symbol": pos.symbol, "address": pos.address, "reason": reason,
            "price": price, "multiple": round(mult, 4),
            "sold_frac": frac, "proceeds_usd": round(proceeds, 2),
            "time": time.time(),
        })
        if pos.remaining_frac <= 0:
            pos.closed, pos.close_reason = True, reason

    if mult <= STOP_LOSS:
        sell(pos.remaining_frac, "stop_loss")
        return events
    for level, frac in TP_LADDER:
        if mult >= level and level not in pos.tp_done:
            pos.tp_done.append(level)
            sell(frac, f"take_profit_{level}x")
    # Tail: after at least one TP, trail the remainder from the peak.
    if not pos.closed and pos.tp_done and price <= pos.peak_price * TAIL_TRAIL:
        sell(pos.remaining_frac, "trailing_tail")
    return events


def position_pnl(pos: Position, price: float | None) -> float:
    unreal = 0.0
    if price and not pos.closed:
        unreal = pos.cost_usd * pos.remaining_frac * (price / pos.entry_price)
    return pos.realized_usd + unreal - pos.cost_usd


# ---------------------------------------------------------------- bot loop
class PaperBot:
    def __init__(self, state_path: Path, balance: float, position_usd: float,
                 max_positions: int, filters: Filters):
        self.state_path, self.filters = state_path, filters
        self.position_usd, self.max_positions = position_usd, max_positions
        self.state = self._load(balance)

    def _load(self, balance: float) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text())
        return {"cash_usd": balance, "start_usd": balance,
                "positions": [], "events": [], "seen": []}

    def save(self):
        self.state_path.write_text(json.dumps(self.state, indent=2))

    def positions(self) -> list[Position]:
        return [Position(**p) for p in self.state["positions"]]

    def _store(self, positions: list[Position]):
        self.state["positions"] = [asdict(p) for p in positions]

    def mark_to_market(self, positions: list[Position]) -> dict[str, float]:
        open_pos = [p for p in positions if not p.closed]
        prices: dict[str, float] = {}
        for i in range(0, len(open_pos), 30):
            chunk = open_pos[i:i + 30]
            pairs = fetch_json(
                f"{API}/tokens/v1/{self.filters.chain}/"
                + ",".join(p.address for p in chunk)) or []
            for pair in pairs:
                addr = (pair.get("baseToken") or {}).get("address")
                price = _num(pair.get("priceUsd"))
                if addr and price > 0:
                    prices[addr] = max(prices.get(addr, 0), price) \
                        if _num((pair.get("liquidity") or {}).get("usd")) > 0 else prices.get(addr, price)
        return prices

    def tick(self, open_new: bool = True) -> dict:
        positions = self.positions()
        prices = self.mark_to_market(positions) if positions else {}
        new_events: list[dict] = []
        for pos in positions:
            if not pos.closed and pos.address in prices:
                for ev in update_position(pos, prices[pos.address]):
                    self.state["cash_usd"] += ev["proceeds_usd"]
                    new_events.append(ev)

        candidates = scan_candidates(self.filters)
        opened = []
        if open_new:
            held = {p.address for p in positions if not p.closed}
            for c in candidates:
                if len([p for p in positions if not p.closed]) >= self.max_positions:
                    break
                if not c["passes"] or c["address"] in held:
                    continue
                if c["address"] in self.state["seen"]:
                    continue  # one shot per token; no revenge re-entry
                if self.state["cash_usd"] < self.position_usd:
                    break
                self.state["cash_usd"] -= self.position_usd
                self.state["seen"].append(c["address"])
                pos = Position(address=c["address"], symbol=c["symbol"] or "?",
                               chain=c["chain"], entry_price=c["price_usd"],
                               entry_time=time.time(), cost_usd=self.position_usd,
                               url=c["url"] or "")
                positions.append(pos)
                opened.append({**c, "entry_price": c["price_usd"]})

        self._store(positions)
        self.state["events"].extend(new_events)
        self.save()
        equity = self.state["cash_usd"] + sum(
            p.cost_usd * p.remaining_frac * (prices.get(p.address, p.entry_price) / p.entry_price)
            for p in positions if not p.closed)
        return {"candidates": candidates, "opened": opened, "events": new_events,
                "positions": [asdict(p) for p in positions],
                "cash_usd": round(self.state["cash_usd"], 2),
                "equity_usd": round(equity, 2),
                "start_usd": self.state["start_usd"]}


def print_report(r: dict):
    passed = [c for c in r["candidates"] if c["passes"]]
    print(f"scanned {len(r['candidates'])} tokens, {len(passed)} passed filters")
    for c in r["candidates"][:10]:
        tag = "PASS" if c["passes"] else "skip"
        print(f"  [{tag}] {c['symbol']} score={c['score']} liq=${c['liquidity_usd']:,.0f} "
              f"fdv=${c['fdv']:,.0f} vol1h=${c['volume_h1']:,.0f} "
              f"tx1h={c['buys_h1'] + c['sells_h1']} buy%={c['buy_ratio_h1']:.0%}"
              + ("" if c["passes"] else f"  ({'; '.join(c['reasons'][:2])})"))
    for o in r["opened"]:
        print(f"  OPEN (paper) {o['symbol']} @ {o['entry_price']}  {o['url']}")
    for e in r["events"]:
        print(f"  SELL (paper) {e['symbol']} {e['reason']} {e['multiple']}x "
              f"proceeds ${e['proceeds_usd']}")
    open_pos = [p for p in r["positions"] if not p["closed"]]
    print(f"paper equity ${r['equity_usd']:,.2f} (start ${r['start_usd']:,.2f}, "
          f"cash ${r['cash_usd']:,.2f}, open {len(open_pos)})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chain", default="solana")
    ap.add_argument("--once", action="store_true", help="one scan/manage tick, then exit")
    ap.add_argument("--interval", type=int, default=60, help="seconds between ticks")
    ap.add_argument("--state", default="paper_state.json")
    ap.add_argument("--balance", type=float, default=1000, help="starting paper USD")
    ap.add_argument("--position-usd", type=float, default=50)
    ap.add_argument("--max-positions", type=int, default=5)
    ap.add_argument("--min-liquidity", type=float, default=Filters.min_liquidity)
    ap.add_argument("--min-fdv", type=float, default=Filters.min_fdv)
    ap.add_argument("--max-fdv", type=float, default=Filters.max_fdv)
    ap.add_argument("--require-socials", action="store_true")
    ap.add_argument("--scan-only", action="store_true", help="report candidates, open nothing")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    filters = Filters(chain=args.chain, min_liquidity=args.min_liquidity,
                      min_fdv=args.min_fdv, max_fdv=args.max_fdv,
                      require_socials=args.require_socials)
    bot = PaperBot(Path(args.state), args.balance, args.position_usd,
                   args.max_positions, filters)
    print("PAPER TRADING ONLY - no wallet, no keys, no real orders.")
    while True:
        report = bot.tick(open_new=not args.scan_only)
        print(json.dumps(report, indent=2, default=str) if args.json
              else "", end="")
        if not args.json:
            print_report(report)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
