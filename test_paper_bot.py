import unittest

from paper_bot import Filters, Position, evaluate, update_position


def pos():
    return Position(address="A", symbol="T", chain="solana",
                    entry_price=1.0, entry_time=0, cost_usd=100)


class ExitRules(unittest.TestCase):
    def test_stop_loss_closes_all(self):
        p = pos()
        events = update_position(p, 0.6)
        self.assertTrue(p.closed)
        self.assertEqual(events[0]["reason"], "stop_loss")
        self.assertAlmostEqual(p.realized_usd, 60)

    def test_tp_ladder_sells_quarters(self):
        p = pos()
        update_position(p, 1.5)
        self.assertAlmostEqual(p.remaining_frac, 0.75)
        update_position(p, 2.0)
        self.assertAlmostEqual(p.remaining_frac, 0.5)
        update_position(p, 3.0)
        self.assertAlmostEqual(p.remaining_frac, 0.25)
        # 25*1.5 + 25*2 + 25*3 = 162.5 realized, tail still open
        self.assertAlmostEqual(p.realized_usd, 162.5)
        self.assertFalse(p.closed)

    def test_trailing_tail_after_tp(self):
        p = pos()
        update_position(p, 2.0)          # TP 1.5x + 2x, peak = 2.0
        events = update_position(p, 1.19)  # below 2.0 * 0.6
        self.assertTrue(p.closed)
        self.assertEqual(events[-1]["reason"], "trailing_tail")

    def test_no_revenge_after_close(self):
        p = pos()
        update_position(p, 0.5)
        self.assertEqual(update_position(p, 5.0), [])


class Screening(unittest.TestCase):
    def base(self, **kw):
        m = {"chain": "solana", "liquidity_usd": 20000, "fdv": 200000,
             "volume_h1": 10000, "buys_h1": 80, "sells_h1": 60,
             "buy_ratio_h1": 80 / 140, "liq_fdv_ratio": 0.1,
             "age_hours": 5, "price_change_h1": 40, "price_usd": 0.001,
             "socials": ["https://x.com/example"], "websites": []}
        m.update(kw)
        return m

    def test_passes(self):
        ok, reasons, score = evaluate(self.base(), Filters())
        self.assertTrue(ok, reasons)
        self.assertGreater(score, 40)

    def test_thin_liquidity_rejected(self):
        ok, reasons, _ = evaluate(
            self.base(liquidity_usd=500, liq_fdv_ratio=0.0025), Filters())
        self.assertFalse(ok)
        self.assertTrue(any("liquidity" in r for r in reasons))

    def test_require_socials(self):
        ok, _, _ = evaluate(self.base(socials=[]),
                            Filters(require_socials=True))
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
