from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

UA_MONTHS_GEN = {
    1: "січня",
    2: "лютого",
    3: "березня",
    4: "квітня",
    5: "травня",
    6: "червня",
    7: "липня",
    8: "серпня",
    9: "вересня",
    10: "жовтня",
    11: "листопада",
    12: "грудня",
}

LEVEL_TITLES = (
    "🧱 Рівень 1/4: Титановий корпус",
    "📸 Рівень 2/4: Камера 200 МП",
    "⚡️ Рівень 3/4: Snapdragon & S Pen",
    "📱 Рівень 4/4: Фінішна пряма",
)


def fmt_uah(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(int(amount)):,} грн".replace(",", " ")


def fmt_ua_date(d: date) -> str:
    return f"{d.day} {UA_MONTHS_GEN[d.month]} {d.year}"


def progress_bar(current: int, target: int, width: int = 12) -> str:
    if target <= 0:
        return "█" * width
    ratio = max(0.0, min(1.0, current / target))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def compute_level(phone_balance: int, goal_amount: int) -> tuple[str, int]:
    if goal_amount <= 0 or phone_balance >= goal_amount:
        return "🏆 ЦІЛЬ ЗАКРИТА! Час забирати S24 Ultra!", 0
    step = max(1, goal_amount // 4)
    idx = min(3, max(0, phone_balance // step))
    next_checkpoint = goal_amount if idx == 3 else (idx + 1) * step
    to_next = max(0, next_checkpoint - phone_balance)
    return LEVEL_TITLES[idx], to_next


def compute_split(amount: int, phone_pct: int, pleasure_pct: int, base_pct: int) -> tuple[int, int, int]:
    total_pct = phone_pct + pleasure_pct + base_pct
    if total_pct != 100:
        # Normalize safely
        phone_pct = int(round(phone_pct * 100 / total_pct)) if total_pct else 70
        pleasure_pct = int(round(pleasure_pct * 100 / total_pct)) if total_pct else 20
        base_pct = 100 - phone_pct - pleasure_pct

    phone_part = int(round(amount * phone_pct / 100))
    pleasure_part = int(round(amount * pleasure_pct / 100))
    base_part = amount - phone_part - pleasure_part
    return phone_part, pleasure_part, base_part


def planned_daily_savings(goal_amount: int, plan_months: int) -> float:
    days = max(1, plan_months * 30)
    return max(1.0, goal_amount / days)


def days_impact(delta_uah: int, goal_amount: int, plan_months: int) -> float:
    daily = planned_daily_savings(goal_amount, plan_months)
    return abs(delta_uah) / daily


def format_days(days_val: float) -> str:
    if days_val < 0.5:
        return "пів дня"
    rounded = int(round(days_val))
    if rounded % 10 == 1 and rounded % 100 != 11:
        word = "день"
    elif rounded % 10 in (2, 3, 4) and rounded % 100 not in (12, 13, 14):
        word = "дні"
    else:
        word = "днів"
    return f"{rounded} {word}"


def estimate_purchase_date(
    *,
    phone_balance: int,
    goal_amount: int,
    plan_months: int,
    today: date,
) -> tuple[int, date | None]:
    remaining = max(0, goal_amount - phone_balance)
    if remaining == 0:
        return 0, today
    daily = planned_daily_savings(goal_amount, plan_months)
    days_left = max(1, int(round(remaining / daily)))
    return days_left, today + timedelta(days=days_left)


def days_left_in_month(today: date, include_today: bool = True) -> int:
    last_day = calendar.monthrange(today.year, today.month)[1]
    left = last_day - today.day + (1 if include_today else 0)
    return max(1, left)


def compute_daily_limits(
    *,
    balances: dict[str, int],
    pleasure_spent_month: int,
    pleasure_monthly_limit: int,
    today: date,
    include_today: bool = True,
) -> dict[str, int]:
    days_left = days_left_in_month(today, include_today=include_today)
    pleasure_bal = balances.get("pleasure", 0)
    base_bal = balances.get("base", 0)

    spendable_total = max(0, pleasure_bal) + max(0, base_bal)
    pleasure_limit_left = max(0, pleasure_monthly_limit - pleasure_spent_month)

    # Effective pleasure room is bounded by both envelope cash (if positive) and monthly soft cap
    effective_pleasure_room = min(pleasure_bal, pleasure_limit_left) if pleasure_bal > 0 else pleasure_limit_left

    total_per_day = spendable_total // days_left if spendable_total > 0 else 0
    pleasure_per_day = max(0, effective_pleasure_room) // days_left

    # Reference daily safe budget for streak evaluation (uses envelope balance if funded, else monthly cap)
    reference_daily = total_per_day if total_per_day > 0 else max(50, pleasure_monthly_limit // 30 + 30)

    return {
        "days_left": days_left,
        "spendable_total": spendable_total,
        "total_per_day": total_per_day,
        "pleasure_limit_left": pleasure_limit_left,
        "pleasure_per_day": pleasure_per_day,
        "reference_daily": reference_daily,
    }


def summarize_period(txs: list[dict[str, Any]]) -> dict[str, Any]:
    income_total = 0
    income_scholarship = 0
    income_work = 0
    income_other = 0

    phone_added = 0
    phone_withdrawn = 0

    pleasure_spent = 0
    base_spent = 0
    total_spent = 0

    nonstop_sum = 0
    nonstop_count = 0
    shawarma_sum = 0
    shawarma_count = 0
    pizza_sum = 0
    pizza_count = 0
    pleasure_other_sum = 0

    groceries_sum = 0
    transport_sum = 0
    base_other_sum = 0

    for tx in txs:
        kind = tx["kind"]
        cat = tx["category"]
        amount = int(tx["amount"])
        p_delta = int(tx["phone_delta"])
        pl_delta = int(tx["pleasure_delta"])
        b_delta = int(tx["base_delta"])

        if p_delta > 0:
            phone_added += p_delta
        elif p_delta < 0:
            phone_withdrawn += -p_delta

        if kind == "income":
            income_total += amount
            if cat == "scholarship":
                income_scholarship += amount
            elif cat == "work":
                income_work += amount
            else:
                income_other += amount
        elif kind == "expense":
            total_spent += amount
            if pl_delta < 0:
                pleasure_spent += -pl_delta
            if b_delta < 0:
                base_spent += -b_delta

            if cat == "nonstop":
                nonstop_sum += amount
                nonstop_count += 1
            elif cat == "shawarma":
                shawarma_sum += amount
                shawarma_count += 1
            elif cat == "pizza":
                pizza_sum += amount
                pizza_count += 1
            elif cat == "pleasure_other":
                pleasure_other_sum += amount
            elif cat == "groceries":
                groceries_sum += amount
            elif cat == "transport":
                transport_sum += amount
            else:
                base_other_sum += amount

    return {
        "income_total": income_total,
        "income_scholarship": income_scholarship,
        "income_work": income_work,
        "income_other": income_other,
        "phone_added": phone_added,
        "phone_withdrawn": phone_withdrawn,
        "phone_net": phone_added - phone_withdrawn,
        "total_spent": total_spent,
        "pleasure_spent": pleasure_spent,
        "base_spent": base_spent,
        "nonstop_sum": nonstop_sum,
        "nonstop_count": nonstop_count,
        "shawarma_sum": shawarma_sum,
        "shawarma_count": shawarma_count,
        "pizza_sum": pizza_sum,
        "pizza_count": pizza_count,
        "pleasure_other_sum": pleasure_other_sum,
        "groceries_sum": groceries_sum,
        "transport_sum": transport_sum,
        "base_other_sum": base_other_sum,
    }


def format_status_message(
    *,
    settings: dict[str, Any],
    balances: dict[str, int],
    today_summary: dict[str, int],
    month_summary: dict[str, Any],
    today: date,
) -> str:
    goal_name = settings["goal_name"]
    goal_amount = int(settings["goal_amount"])
    plan_months = int(settings["plan_months"])
    pleasure_limit = int(settings["pleasure_monthly_limit"])
    monthly_phone_plan = max(1, int(round(goal_amount / max(1, plan_months))))

    phone_bal = balances["phone"]
    pleasure_bal = balances["pleasure"]
    base_bal = balances["base"]

    pct = min(100, int(round(max(0, phone_bal) * 100 / goal_amount))) if goal_amount > 0 else 100
    bar = progress_bar(phone_bal, goal_amount)
    level_title, to_next = compute_level(phone_bal, goal_amount)
    days_left_goal, est_date = estimate_purchase_date(
        phone_balance=phone_bal,
        goal_amount=goal_amount,
        plan_months=plan_months,
        today=today,
    )

    limits = compute_daily_limits(
        balances=balances,
        pleasure_spent_month=month_summary["pleasure_spent"],
        pleasure_monthly_limit=pleasure_limit,
        today=today,
        include_today=True,
    )

    lines = [
        f"📱 <b>{goal_name}</b>",
        f"<code>[{bar}]</code> <b>{pct}%</b>",
        f"Назбирано: <b>{fmt_uah(phone_bal)}</b> з {fmt_uah(goal_amount)}",
        f"{level_title}",
    ]
    if to_next > 0:
        lines.append(f"До наступного рівня: <b>{fmt_uah(to_next)}</b>")
    if days_left_goal > 0 and est_date is not None:
        lines.append(
            f"🎯 Прогноз (план {fmt_uah(monthly_phone_plan)}/міс): <b>~{fmt_ua_date(est_date)}</b> (ще ~{format_days(days_left_goal)})"
        )

    lines.extend(
        [
            "",
            "🗂 <b>Твої 3 конверти:</b>",
            f"• 📱 S24 Ultra: <b>{fmt_uah(phone_bal)}</b>",
            f"• ⚡️ Кайфи: <b>{fmt_uah(pleasure_bal)}</b>  <i>(ліміт міс.: {fmt_uah(month_summary['pleasure_spent'])} / {fmt_uah(pleasure_limit)})</i>",
            f"• 🛒 База: <b>{fmt_uah(base_bal)}</b>",
            "",
            f"📅 <b>Сьогодні витрачено:</b> {fmt_uah(today_summary['spent_total'])}",
        ]
    )

    if limits["total_per_day"] > 0:
        lines.append(
            f"🛡 <b>Денний ліміт:</b> ~<b>{fmt_uah(limits['total_per_day'])}/день</b> "
            f"(з них на Кайфи ~{fmt_uah(limits['pleasure_per_day'])}/день)"
        )
    else:
        lines.append(
            f"🛡 <b>Орієнтир на Кайфи:</b> ~<b>{fmt_uah(limits['pleasure_per_day'])}/день</b> "
            f"(докинь дохід кнопками 🎓 +Стипа або 💼 +Ворк)"
        )

    lines.append(f"🔥 <b>Стрік без перевитрат:</b> {int(settings['streak_days'])} дн.")
    return "\n".join(lines)


def format_report_message(
    *,
    title: str,
    settings: dict[str, Any],
    summary: dict[str, Any],
    is_monthly: bool,
) -> str:
    goal_amount = int(settings["goal_amount"])
    plan_months = int(settings["plan_months"])
    monthly_phone_plan = max(1, int(round(goal_amount / max(1, plan_months))))
    pleasure_limit = int(settings["pleasure_monthly_limit"])
    work_target = int(settings["work_target_monthly"])

    lines = [
        f"📈 <b>Звіт: {title}</b>",
        "",
        f"💰 <b>Доходи: {fmt_uah(summary['income_total'])}</b>",
        f"• 🎓 Стипендія: {fmt_uah(summary['income_scholarship'])}",
        f"• 💼 Ворк ТГ: {fmt_uah(summary['income_work'])}"
        + (f" <i>(ціль {fmt_uah(work_target)}/міс)</i>" if is_monthly else ""),
    ]
    if summary["income_other"] > 0:
        lines.append(f"• 💵 Інше: {fmt_uah(summary['income_other'])}")

    lines.extend(
        [
            "",
            f"📱 <b>У скарбничку S24 Ultra:</b> +{fmt_uah(summary['phone_net'])}"
            + (f" <i>(план {fmt_uah(monthly_phone_plan)}/міс)</i>" if is_monthly else ""),
        ]
    )
    if summary["phone_withdrawn"] > 0:
        lines.append(f"  ⚠️ Забрано зі скарбнички: -{fmt_uah(summary['phone_withdrawn'])}")

    lines.extend(
        [
            "",
            f"⚡️ <b>Кайфи: {fmt_uah(summary['pleasure_spent'])}</b>"
            + (f" / {fmt_uah(pleasure_limit)}" if is_monthly else ""),
            f"• ⚡️ Нон Стоп: {summary['nonstop_count']} шт — {fmt_uah(summary['nonstop_sum'])}",
            f"• 🌯 Шавуха: {summary['shawarma_count']} шт — {fmt_uah(summary['shawarma_sum'])}",
            f"• 🍕 Піца: {summary['pizza_count']} шт — {fmt_uah(summary['pizza_sum'])}",
        ]
    )
    if summary["pleasure_other_sum"] > 0:
        lines.append(f"• 🥤 Інші кайфи: {fmt_uah(summary['pleasure_other_sum'])}")

    if summary["pleasure_spent"] > 0 and goal_amount > 0:
        pct_of_goal = round(summary["pleasure_spent"] * 100 / goal_amount, 1)
        lines.append(f"  <i>(Кайфи за період = {pct_of_goal}% від твоїх 12к на телефон)</i>")

    lines.extend(
        [
            "",
            f"🛒 <b>База: {fmt_uah(summary['base_spent'])}</b>",
            f"• 🛒 Продукти: {fmt_uah(summary['groceries_sum'])}",
            f"• 🚌 Проїзд: {fmt_uah(summary['transport_sum'])}",
            f"• 📦 Інше: {fmt_uah(summary['base_other_sum'])}",
            "",
            f"🧾 <b>Разом витрачено:</b> {fmt_uah(summary['total_spent'])}",
        ]
    )
    return "\n".join(lines)
