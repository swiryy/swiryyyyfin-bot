from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .finance import compute_split, fmt_uah

BTN_NONSTOP = "⚡️ Нон Стоп"
BTN_SHAWARMA = "🌯 Шавуха"
BTN_PIZZA = "🍕 Піца"
BTN_WORK = "💼 +Ворк"
BTN_SCHOLARSHIP = "🎓 +Стипа"
BTN_OTHER_EXP = "💸 Інша витрата"
BTN_STATUS = "📊 Статус"
BTN_REPORT = "📈 Звіт"
BTN_SETTINGS = "⚙️ Налаштування"


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_NONSTOP), KeyboardButton(text=BTN_SHAWARMA), KeyboardButton(text=BTN_PIZZA)],
            [KeyboardButton(text=BTN_WORK), KeyboardButton(text=BTN_SCHOLARSHIP), KeyboardButton(text=BTN_OTHER_EXP)],
            [KeyboardButton(text=BTN_STATUS), KeyboardButton(text=BTN_REPORT), KeyboardButton(text=BTN_SETTINGS)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Наприклад: 55 нон, 160 шава, +400 ворк",
    )


def preset_expense_kb(category: str, amounts: tuple[int, ...]) -> InlineKeyboardMarkup:
    row1 = [
        InlineKeyboardButton(text=f"{amt} грн", callback_data=f"qexp:{category}:{amt}")
        for amt in amounts[:2]
    ]
    row2 = [
        InlineKeyboardButton(text=f"{amt} грн", callback_data=f"qexp:{category}:{amt}")
        for amt in amounts[2:4]
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            row1,
            row2,
            [
                InlineKeyboardButton(text="✏️ Своя сума", callback_data=f"qexp_custom:{category}"),
                InlineKeyboardButton(text="✖️ Скасувати", callback_data="cancel"),
            ],
        ]
    )


def work_presets_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="+300 грн", callback_data="qwork:300"),
                InlineKeyboardButton(text="+500 грн", callback_data="qwork:500"),
            ],
            [
                InlineKeyboardButton(text="+1 000 грн", callback_data="qwork:1000"),
                InlineKeyboardButton(text="+1 500 грн", callback_data="qwork:1500"),
            ],
            [
                InlineKeyboardButton(text="✏️ Своя сума", callback_data="qwork_custom"),
                InlineKeyboardButton(text="✖️ Скасувати", callback_data="cancel"),
            ],
        ]
    )


def other_expense_category_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⚡️ Кайфи (інше)", callback_data="qexp_custom:pleasure_other"),
                InlineKeyboardButton(text="🛒 Продукти", callback_data="qexp_custom:groceries"),
            ],
            [
                InlineKeyboardButton(text="🚌 Проїзд", callback_data="qexp_custom:transport"),
                InlineKeyboardButton(text="🛒 База (інше)", callback_data="qexp_custom:base_other"),
            ],
            [InlineKeyboardButton(text="✖️ Скасувати", callback_data="cancel")],
        ]
    )


def income_split_kb(pending_id: int, amount: int, settings: dict[str, Any]) -> InlineKeyboardMarkup:
    p_pct = int(settings["split_phone_pct"])
    pl_pct = int(settings["split_pleasure_pct"])
    b_pct = int(settings["split_base_pct"])

    p1, pl1, b1 = compute_split(amount, p_pct, pl_pct, b_pct)
    p2, pl2, b2 = compute_split(amount, 75, 15, 10)

    rows = [
        [
            InlineKeyboardButton(
                text=f"✅ Авто ({p_pct}/{pl_pct}/{b_pct}): 📱{p1} · ⚡️{pl1} · 🛒{b1}",
                callback_data=f"split:{pending_id}:default",
            )
        ]
    ]
    if (p_pct, pl_pct, b_pct) != (75, 15, 10):
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🔥 Темп 3 міс (75/15/10): 📱{p2} · ⚡️{pl2} · 🛒{b2}",
                    callback_data=f"split:{pending_id}:fast",
                )
            ]
        )
    rows.extend(
        [
            [
                InlineKeyboardButton(
                    text=f"📱 Все на S24 Ultra (+{fmt_uah(amount)})",
                    callback_data=f"split:{pending_id}:all_phone",
                )
            ],
            [
                InlineKeyboardButton(text="⚡️ У Кайфи", callback_data=f"split:{pending_id}:all_pleasure"),
                InlineKeyboardButton(text="🛒 У Базу", callback_data=f"split:{pending_id}:all_base"),
            ],
            [InlineKeyboardButton(text="✖️ Скасувати", callback_data=f"split:{pending_id}:cancel")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ambiguous_amount_kb(pending_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⚡️ Витрата (Кайфи)", callback_data=f"amb:{pending_id}:pleasure"),
                InlineKeyboardButton(text="🛒 Витрата (База)", callback_data=f"amb:{pending_id}:base"),
            ],
            [
                InlineKeyboardButton(text="💼 Дохід (Ворк ТГ)", callback_data=f"amb:{pending_id}:work"),
                InlineKeyboardButton(text="📱 На S24 Ultra", callback_data=f"amb:{pending_id}:phone_add"),
            ],
            [InlineKeyboardButton(text="✖️ Скасувати", callback_data=f"amb:{pending_id}:cancel")],
        ]
    )


def undo_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="↩️ Скасувати цю операцію", callback_data="undo_last")]
        ]
    )


def status_actions_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Переказ між конвертами", callback_data="transfer:start"),
                InlineKeyboardButton(text="📜 Історія", callback_data="history:show"),
            ],
            [InlineKeyboardButton(text="↩️ Скасувати останнє", callback_data="undo_last")],
        ]
    )


def report_period_kb(active: str) -> InlineKeyboardMarkup:
    month_label = "• 🗓 За місяць •" if active == "month" else "🗓 За місяць"
    week_label = "• 📅 За 7 днів •" if active == "week" else "📅 За 7 днів"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=month_label, callback_data="report:month"),
                InlineKeyboardButton(text=week_label, callback_data="report:week"),
            ]
        ]
    )


def settings_kb(settings: dict[str, Any]) -> InlineKeyboardMarkup:
    checkin_state = "Увімк 🔔" if int(settings["checkin_enabled"]) else "Вимк 🔕"
    p = int(settings["split_phone_pct"])
    pl = int(settings["split_pleasure_pct"])
    b = int(settings["split_base_pct"])
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🎯 Ціль: {fmt_uah(settings['goal_amount'])}",
                    callback_data="set:goal",
                ),
                InlineKeyboardButton(
                    text=f"📆 План: {settings['plan_months']} міс.",
                    callback_data="set:months",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=f"📊 Спліт: {p}/{pl}/{b}%",
                    callback_data="set:split",
                ),
                InlineKeyboardButton(
                    text=f"⚡️ Ліміт Кайфи: {fmt_uah(settings['pleasure_monthly_limit'])}",
                    callback_data="set:pleasure_limit",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=f"🎓 Стипендія: {fmt_uah(settings['scholarship_amount'])}",
                    callback_data="set:scholarship",
                ),
                InlineKeyboardButton(
                    text=f"Чекін 21:00: {checkin_state}",
                    callback_data="set:toggle_checkin",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💼 Задати стартовий баланс",
                    callback_data="set:init_balance",
                )
            ],
        ]
    )


def transfer_direction_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⚡️ Кайфи → 📱 S24 Ultra", callback_data="transfer:dir:pleasure:phone")],
            [InlineKeyboardButton(text="🛒 База → 📱 S24 Ultra", callback_data="transfer:dir:base:phone")],
            [InlineKeyboardButton(text="🛒 База → ⚡️ Кайфи", callback_data="transfer:dir:base:pleasure")],
            [InlineKeyboardButton(text="⚡️ Кайфи → 🛒 База", callback_data="transfer:dir:pleasure:base")],
            [InlineKeyboardButton(text="📱 S24 Ultra → 🛒 База (крайній випадок)", callback_data="transfer:dir:phone:base")],
            [InlineKeyboardButton(text="✖️ Скасувати", callback_data="cancel")],
        ]
    )


def init_balance_envelope_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📱 Поповнити S24 Ultra", callback_data="initbal:phone")],
            [InlineKeyboardButton(text="⚡️ Поповнити Кайфи", callback_data="initbal:pleasure")],
            [InlineKeyboardButton(text="🛒 Поповнити Базу", callback_data="initbal:base")],
            [InlineKeyboardButton(text="✖️ Скасувати", callback_data="cancel")],
        ]
    )
