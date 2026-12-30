from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from aiogram import Bot

from .db import Database
from .finance import (
    compute_daily_limits,
    fmt_uah,
    format_report_message,
    summarize_period,
)
from .keyboards import status_actions_kb

logger = logging.getLogger(__name__)


async def run_daily_checkin_for_user(bot: Bot, db: Database, user_settings: dict) -> None:
    user_id = int(user_settings["user_id"])
    chat_id = int(user_settings["chat_id"])
    now = db.now()
    today = now.date()
    today_str = today.strftime("%Y-%m-%d")

    month_start = today.replace(day=1).strftime("%Y-%m-%d")
    month_txs = await db.get_transactions_in_range(user_id, month_start, today_str)
    month_summary = summarize_period(month_txs)
    today_summary = await db.get_today_summary(user_id, today_str)
    balances = await db.get_balances(user_id)

    limits_today = compute_daily_limits(
        balances=balances,
        pleasure_spent_month=month_summary["pleasure_spent"],
        pleasure_monthly_limit=int(user_settings["pleasure_monthly_limit"]),
        today=today,
        include_today=True,
    )
    tomorrow = today + timedelta(days=1)
    limits_tomorrow = compute_daily_limits(
        balances=balances,
        pleasure_spent_month=month_summary["pleasure_spent"],
        pleasure_monthly_limit=int(user_settings["pleasure_monthly_limit"]),
        today=tomorrow,
        include_today=True,
    )

    within_limit = (
        today_summary["phone_withdrawn"] == 0
        and today_summary["spent_total"] <= limits_today["reference_daily"]
        and balances["pleasure"] >= 0
    )

    old_streak = int(user_settings["streak_days"])
    new_streak = old_streak + 1 if within_limit else 0

    await db.update_user_settings(
        user_id,
        streak_days=new_streak,
        last_checkin_date=today_str,
    )

    streak_line = (
        f"🔥 <b>Стрік без перевитрат: {new_streak} дн.</b> — красава, тримаєш темп!"
        if within_limit
        else "⚠️ Сьогодні вийшло трохи за ліміт — стрік скинуто на 0, завтра новий забіг!"
    )

    tomorrow_line = (
        f"🛡 <b>Ліміт на завтра:</b> ~<b>{fmt_uah(limits_tomorrow['total_per_day'])}</b> "
        f"(на Кайфи ~{fmt_uah(limits_tomorrow['pleasure_per_day'])})"
        if limits_tomorrow["total_per_day"] > 0
        else f"🛡 <b>Орієнтир на Кайфи на завтра:</b> ~<b>{fmt_uah(limits_tomorrow['pleasure_per_day'])}</b>"
    )

    text = "\n".join(
        [
            "🕘 <b>Вечірній чекін (21:00)</b>",
            "",
            "Нічого не забув записати за сьогодні? Якщо брав Нон Стоп, шавуху чи прилетів ворк — просто кинь у чат (напр. <code>55 нон</code>).",
            "",
            f"📅 <b>За сьогодні:</b> витрачено {fmt_uah(today_summary['spent_total'])}, доходів {fmt_uah(today_summary['income_total'])}",
            f"📱 <b>S24 Ultra:</b> {fmt_uah(balances['phone'])} / {fmt_uah(user_settings['goal_amount'])}",
            tomorrow_line,
            streak_line,
        ]
    )

    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=status_actions_kb())
    except Exception:
        logger.exception("Failed to send evening check-in to user %s", user_id)


async def run_weekly_digest_for_user(bot: Bot, db: Database, user_settings: dict) -> None:
    user_id = int(user_settings["user_id"])
    chat_id = int(user_settings["chat_id"])
    today = db.now().date()
    today_str = today.strftime("%Y-%m-%d")
    start_str = (today - timedelta(days=6)).strftime("%Y-%m-%d")

    txs = await db.get_transactions_in_range(user_id, start_str, today_str)
    summary = summarize_period(txs)
    text = "📆 <b>Тижневий підсумок</b>\n\n" + format_report_message(
        title="останні 7 днів",
        settings=user_settings,
        summary=summary,
        is_monthly=False,
    )

    await db.update_user_settings(user_id, last_weekly_date=today_str)
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Failed to send weekly digest to user %s", user_id)


async def scheduler_loop(bot: Bot, db: Database) -> None:
    """Lightweight timezone-aware scheduler loop for 21:00 check-in & Sunday 20:00 digest."""
    logger.info("Scheduler started (tz=%s)", db.tz.key)
    while True:
        try:
            now = db.now()
            today_str = now.strftime("%Y-%m-%d")
            users = await db.list_checkin_users()

            for user in users:
                # 1. Daily evening check-in (default 21:00)
                c_hour = int(user["checkin_hour"])
                c_min = int(user["checkin_minute"])
                if (
                    user.get("last_checkin_date") != today_str
                    and (now.hour > c_hour or (now.hour == c_hour and now.minute >= c_min))
                    and now.hour <= c_hour + 2
                ):
                    await run_daily_checkin_for_user(bot, db, user)

                # 2. Sunday 20:00 weekly summary
                if (
                    now.weekday() == 6
                    and now.hour == 20
                    and user.get("last_weekly_date") != today_str
                ):
                    await run_weekly_digest_for_user(bot, db, user)

        except asyncio.CancelledError:
            logger.info("Scheduler stopped")
            raise
        except Exception:
            logger.exception("Scheduler tick error")

        await asyncio.sleep(30)
