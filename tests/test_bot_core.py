from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from bot.db import Database
from bot.finance import (
    compute_daily_limits,
    compute_level,
    compute_split,
    days_impact,
    estimate_purchase_date,
    format_report_message,
    format_status_message,
    summarize_period,
)
from bot.parser import parse_amount_string, parse_quick_message


class ParserTests(unittest.TestCase):
    def test_expenses_fast_text(self) -> None:
        e1 = parse_quick_message("55 нон")
        assert e1 is not None
        self.assertEqual((e1.kind, e1.amount, e1.envelope, e1.category), ("expense", 55, "pleasure", "nonstop"))

        e2 = parse_quick_message("-160 шава")
        assert e2 is not None
        self.assertEqual((e2.kind, e2.amount, e2.envelope, e2.category), ("expense", 160, "pleasure", "shawarma"))

        e3 = parse_quick_message("піца 280 грн")
        assert e3 is not None
        self.assertEqual((e3.kind, e3.amount, e3.envelope, e3.category), ("expense", 280, "pleasure", "pizza"))

        e4 = parse_quick_message("120 атб")
        assert e4 is not None
        self.assertEqual((e4.kind, e4.amount, e4.envelope, e4.category), ("expense", 120, "base", "groceries"))

    def test_income_and_k_shorthand(self) -> None:
        i1 = parse_quick_message("+400 ворк")
        assert i1 is not None
        self.assertEqual((i1.kind, i1.amount, i1.category), ("income", 400, "work"))

        i2 = parse_quick_message("+4к стипа")
        assert i2 is not None
        self.assertEqual((i2.kind, i2.amount, i2.category), ("income", 4000, "scholarship"))

        i3 = parse_quick_message("1.5к ворк")
        assert i3 is not None
        self.assertEqual((i3.kind, i3.amount, i3.category), ("income", 1500, "work"))

    def test_ambiguous_number(self) -> None:
        a = parse_quick_message("75")
        assert a is not None
        self.assertEqual((a.kind, a.amount), ("ambiguous", 75))

    def test_amount_string(self) -> None:
        self.assertEqual(parse_amount_string("12к"), 12000)
        self.assertEqual(parse_amount_string("1,5к"), 1500)
        self.assertEqual(parse_amount_string("4000 грн"), 4000)


class FinanceMathTests(unittest.TestCase):
    def test_split_preserves_total(self) -> None:
        p, pl, b = compute_split(4000, 70, 20, 10)
        self.assertEqual((p, pl, b), (2800, 800, 400))
        self.assertEqual(p + pl + b, 4000)

        p2, pl2, b2 = compute_split(333, 70, 20, 10)
        self.assertEqual(p2 + pl2 + b2, 333)

    def test_levels_and_days_impact(self) -> None:
        lvl1, to_next1 = compute_level(0, 12000)
        self.assertIn("1/4", lvl1)
        self.assertEqual(to_next1, 3000)

        lvl3, to_next3 = compute_level(6500, 12000)
        self.assertIn("3/4", lvl3)
        self.assertEqual(to_next3, 2500)

        done, to_next_done = compute_level(12000, 12000)
        self.assertIn("ЗАКРИТА", done)
        self.assertEqual(to_next_done, 0)

        # 12000 over 3 months = 133.33/day -> 400 UAH = 3 days
        self.assertAlmostEqual(days_impact(400, 12000, 3), 3.0, places=2)

        days_left, est = estimate_purchase_date(
            phone_balance=4000, goal_amount=12000, plan_months=3, today=date(2027, 1, 1)
        )
        self.assertEqual(days_left, 60)
        self.assertEqual(est, date(2027, 3, 2))

    def test_daily_limits(self) -> None:
        limits = compute_daily_limits(
            balances={"phone": 3000, "pleasure": 800, "base": 400},
            pleasure_spent_month=200,
            pleasure_monthly_limit=1200,
            today=date(2027, 1, 22),
            include_today=True,
        )
        self.assertEqual(limits["days_left"], 10)
        self.assertEqual(limits["total_per_day"], 120)
        self.assertEqual(limits["pleasure_per_day"], 80)


class DatabaseFlowTests(unittest.TestCase):
    def test_full_db_lifecycle(self) -> None:
        asyncio.run(self._run_db_scenario())

    async def _run_db_scenario(self) -> None:
        tz = ZoneInfo("Europe/Kyiv")
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db", tz)
            await db.connect()
            try:
                settings = await db.ensure_user(12345, 12345)
                self.assertEqual(settings["goal_amount"], 12000)

                # Scholarship split 70/20/10
                p, pl, b = compute_split(4000, 70, 20, 10)
                await db.record_transaction(
                    user_id=12345,
                    kind="income",
                    category="scholarship",
                    label="🎓 Стипендія",
                    amount=4000,
                    phone_delta=p,
                    pleasure_delta=pl,
                    base_delta=b,
                    at=datetime(2027, 1, 5, 12, 0, tzinfo=tz),
                )

                # Expenses
                await db.record_transaction(
                    user_id=12345,
                    kind="expense",
                    category="nonstop",
                    label="⚡️ Нон Стоп",
                    amount=55,
                    pleasure_delta=-55,
                    at=datetime(2027, 1, 5, 14, 0, tzinfo=tz),
                )
                await db.record_transaction(
                    user_id=12345,
                    kind="expense",
                    category="shawarma",
                    label="🌯 Шавуха",
                    amount=160,
                    pleasure_delta=-160,
                    at=datetime(2027, 1, 5, 18, 0, tzinfo=tz),
                )

                balances = await db.get_balances(12345)
                self.assertEqual(balances, {"phone": 2800, "pleasure": 585, "base": 400})

                txs = await db.get_transactions_in_range(12345, "2027-01-01", "2027-01-31")
                summary = summarize_period(txs)
                self.assertEqual(summary["nonstop_count"], 1)
                self.assertEqual(summary["shawarma_sum"], 160)
                self.assertEqual(summary["pleasure_spent"], 215)

                status_text = format_status_message(
                    settings=settings,
                    balances=balances,
                    today_summary=await db.get_today_summary(12345, "2027-01-05"),
                    month_summary=summary,
                    today=date(2027, 1, 5),
                )
                self.assertIn("Samsung S24 Ultra", status_text)
                self.assertIn("2 800 грн", status_text)

                report_text = format_report_message(
                    title="цей місяць",
                    settings=settings,
                    summary=summary,
                    is_monthly=True,
                )
                self.assertIn("Нон Стоп: 1 шт", report_text)

                # Undo last (shawarma)
                undone = await db.undo_last_transaction(12345)
                assert undone is not None
                self.assertEqual(undone["amount"], 160)
                balances_after = await db.get_balances(12345)
                self.assertEqual(balances_after["pleasure"], 745)
            finally:
                await db.close()


if __name__ == "__main__":
    unittest.main()
