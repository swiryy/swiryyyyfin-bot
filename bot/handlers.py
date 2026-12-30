from __future__ import annotations

from datetime import timedelta
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, TelegramObject

from .db import Database
from .finance import (
    compute_split,
    days_impact,
    fmt_uah,
    format_days,
    format_report_message,
    format_status_message,
    progress_bar,
    summarize_period,
)
from .keyboards import (
    BTN_NONSTOP,
    BTN_OTHER_EXP,
    BTN_PIZZA,
    BTN_REPORT,
    BTN_SCHOLARSHIP,
    BTN_SETTINGS,
    BTN_SHAWARMA,
    BTN_STATUS,
    BTN_WORK,
    ambiguous_amount_kb,
    income_split_kb,
    init_balance_envelope_kb,
    main_menu_kb,
    other_expense_category_kb,
    preset_expense_kb,
    report_period_kb,
    settings_kb,
    status_actions_kb,
    transfer_direction_kb,
    undo_kb,
    work_presets_kb,
)
from .parser import parse_amount_string, parse_quick_message

router = Router()

CATEGORY_META: dict[str, tuple[str, str]] = {
    "nonstop": ("pleasure", "⚡️ Нон Стоп"),
    "shawarma": ("pleasure", "🌯 Шавуха"),
    "pizza": ("pleasure", "🍕 Піца"),
    "pleasure_other": ("pleasure", "⚡️ Кайфи"),
    "groceries": ("base", "🛒 Продукти"),
    "transport": ("base", "🚌 Проїзд"),
    "base_other": ("base", "🛒 База"),
}

ENVELOPE_NAMES = {
    "phone": "📱 S24 Ultra",
    "pleasure": "⚡️ Кайфи",
    "base": "🛒 База",
}


class InputStates(StatesGroup):
    waiting_custom_expense = State()
    waiting_custom_work = State()
    waiting_transfer_amount = State()
    waiting_init_balance = State()
    waiting_goal_amount = State()
    waiting_plan_months = State()
    waiting_split_pcts = State()
    waiting_pleasure_limit = State()
    waiting_scholarship_amount = State()


class AccessMiddleware(BaseMiddleware):
    def __init__(self, allowed_user_id: int | None) -> None:
        self.allowed_user_id = allowed_user_id

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if self.allowed_user_id is None:
            return await handler(event, data)

        user = data.get("event_from_user")
        if user is not None and user.id != self.allowed_user_id:
            if isinstance(event, Message):
                await event.answer("🔒 Це приватний фінансовий бот.")
            elif isinstance(event, CallbackQuery):
                await event.answer("🔒 Немає доступу.", show_alert=True)
            return None
        return await handler(event, data)


async def _get_month_summary(db: Database, user_id: int) -> dict[str, Any]:
    today = db.now().date()
    start = today.replace(day=1).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")
    txs = await db.get_transactions_in_range(user_id, start, end)
    return summarize_period(txs)


async def _commit_expense(
    db: Database,
    user_id: int,
    chat_id: int,
    amount: int,
    envelope: str,
    category: str,
    label: str,
) -> str:
    settings = await db.ensure_user(user_id, chat_id)
    deltas = {"phone_delta": 0, "pleasure_delta": 0, "base_delta": 0}
    deltas[f"{envelope}_delta"] = -amount

    await db.record_transaction(
        user_id=user_id,
        kind="expense",
        category=category,
        label=label,
        amount=amount,
        **deltas,
    )

    balances = await db.get_balances(user_id)
    month_summary = await _get_month_summary(db, user_id)
    pleasure_limit = int(settings["pleasure_monthly_limit"])

    lines = [
        f"✅ Записав витрату: <b>{label}</b> — <b>-{fmt_uah(amount)}</b>",
        f"Конверт {ENVELOPE_NAMES[envelope]}: <b>{fmt_uah(balances[envelope])}</b>",
    ]

    if category == "nonstop":
        lines.append(
            f"⚡️ Нон Стопів за місяць: <b>{month_summary['nonstop_count']} шт</b> ({fmt_uah(month_summary['nonstop_sum'])})"
        )
    elif category == "shawarma":
        lines.append(
            f"🌯 Шавух за місяць: <b>{month_summary['shawarma_count']} шт</b> ({fmt_uah(month_summary['shawarma_sum'])})"
        )
    elif category == "pizza":
        lines.append(
            f"🍕 Піц за місяць: <b>{month_summary['pizza_count']} шт</b> ({fmt_uah(month_summary['pizza_sum'])})"
        )

    if envelope == "pleasure":
        lines.append(
            f"Ліміт Кайфів за місяць: <b>{fmt_uah(month_summary['pleasure_spent'])} / {fmt_uah(pleasure_limit)}</b>"
        )
        if month_summary["pleasure_spent"] > pleasure_limit or balances["pleasure"] < 0:
            delay = days_impact(amount, int(settings["goal_amount"]), int(settings["plan_months"]))
            lines.append(
                f"⚠️ <i>Вийшов за ліміт Кайфів — якщо перекривати зі скарбнички, S24 Ultra відсунеться на +{format_days(delay)}!</i>"
            )
    elif envelope == "phone":
        delay = days_impact(amount, int(settings["goal_amount"]), int(settings["plan_months"]))
        lines.append(f"⚠️ <i>Забрано зі скарбнички: S24 Ultra відсунувся на +{format_days(delay)}.</i>")

    return "\n".join(lines)


async def _offer_income_split(
    message: Message,
    db: Database,
    user_id: int,
    chat_id: int,
    amount: int,
    category: str,
    label: str,
) -> None:
    settings = await db.ensure_user(user_id, chat_id)
    pending_id = await db.create_pending_action(
        user_id=user_id,
        action_type="income_split",
        amount=amount,
        category=category,
        label=label,
    )
    text = (
        f"💰 <b>Дохід: {label} (+{fmt_uah(amount)})</b>\n\n"
        f"Як розкидаємо по 3 конвертах під твій план <b>{settings['plan_months']} міс.</b> на {settings['goal_name']}?"
    )
    await message.answer(
        text,
        reply_markup=income_split_kb(pending_id, amount, settings),
    )


async def _send_status(target: Message, db: Database, user_id: int, chat_id: int) -> None:
    settings = await db.ensure_user(user_id, chat_id)
    balances = await db.get_balances(user_id)
    today = db.now().date()
    today_summary = await db.get_today_summary(user_id, today.strftime("%Y-%m-%d"))
    month_summary = await _get_month_summary(db, user_id)

    text = format_status_message(
        settings=settings,
        balances=balances,
        today_summary=today_summary,
        month_summary=month_summary,
        today=today,
    )
    await target.answer(text, reply_markup=status_actions_kb())


async def _render_report(db: Database, user_id: int, chat_id: int, period: str) -> str:
    settings = await db.ensure_user(user_id, chat_id)
    today = db.now().date()
    end_str = today.strftime("%Y-%m-%d")

    if period == "week":
        start_str = (today - timedelta(days=6)).strftime("%Y-%m-%d")
        txs = await db.get_transactions_in_range(user_id, start_str, end_str)
        return format_report_message(
            title="останні 7 днів",
            settings=settings,
            summary=summarize_period(txs),
            is_monthly=False,
        )

    start_str = today.replace(day=1).strftime("%Y-%m-%d")
    txs = await db.get_transactions_in_range(user_id, start_str, end_str)
    return format_report_message(
        title="цей місяць",
        settings=settings,
        summary=summarize_period(txs),
        is_monthly=True,
    )


# ==================== COMMANDS ====================


@router.message(CommandStart(), StateFilter("*"))
async def cmd_start(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    settings = await db.ensure_user(message.from_user.id, message.chat.id)

    welcome = (
        f"Йоу! Бот <b>swiryyyyfin</b> запущений — збираємо на <b>{settings['goal_name']}</b> 🔥\n\n"
        f"🎯 <b>Ціль:</b> {fmt_uah(settings['goal_amount'])} за {settings['plan_months']} міс. (~4 000 грн/міс)\n"
        f"🗂 <b>3 конверти:</b> 📱 S24 Ultra · ⚡️ Кайфи (ліміт {fmt_uah(settings['pleasure_monthly_limit'])}/міс) · 🛒 База\n\n"
        "<b>Як користуватись за 2 секунди:</b>\n"
        "• Тисни кнопки знизу (<code>⚡️ Нон Стоп</code>, <code>🌯 Шавуха</code>, <code>🍕 Піца</code>, <code>💼 +Ворк</code>, <code>🎓 +Стипа</code>)\n"
        "• Або просто пиши текстом:\n"
        "  <code>55 нон</code> · <code>160 шава</code> · <code>280 піца</code>\n"
        "  <code>120 атб</code> · <code>+400 ворк</code> · <code>+4к стипа</code>\n\n"
        "🕘 Щодня о <b>21:00</b> прилетить вечірній чекін із денним лімітом і стріком.\n"
        f"🔐 Твій Telegram ID: <code>{message.from_user.id}</code> (впиши його в <code>ALLOWED_USER_ID</code> у <code>.env</code>, щоб ніхто чужий не зайшов)."
    )
    await message.answer(welcome, reply_markup=main_menu_kb())
    await _send_status(message, db, message.from_user.id, message.chat.id)


@router.message(Command("help"), StateFilter("*"))
async def cmd_help(message: Message) -> None:
    text = (
        "📖 <b>Шпаргалка команд:</b>\n\n"
        "• <code>55 нон</code> / <code>160 шава</code> / <code>280 піца</code> — витрата в ⚡️ Кайфи\n"
        "• <code>120 атб</code> / <code>20 маршрутка</code> — витрата в 🛒 Базу\n"
        "• <code>+400 ворк</code> / <code>+4к стипа</code> — дохід з авто-розподілом\n"
        "• <code>/status</code> — прогрес на S24 Ultra і 3 конверти\n"
        "• <code>/report</code> — звіт за місяць / тиждень\n"
        "• <code>/history</code> — останні 10 операцій\n"
        "• <code>/undo</code> — скасувати останню операцію\n"
        "• <code>/transfer</code> — переказ між конвертами\n"
        "• <code>/goal 12000</code> — швидко змінити суму цілі\n"
        "• <code>/myid</code> — показати твій Telegram ID"
    )
    await message.answer(text, reply_markup=main_menu_kb())


@router.message(Command("myid"))
async def cmd_myid(message: Message) -> None:
    assert message.from_user is not None
    await message.answer(f"🆔 Твій Telegram User ID: <code>{message.from_user.id}</code>")


@router.message(Command("status"), StateFilter("*"))
@router.message(F.text == BTN_STATUS, StateFilter("*"))
async def cmd_status(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    await _send_status(message, db, message.from_user.id, message.chat.id)


@router.message(Command("report"), StateFilter("*"))
@router.message(F.text == BTN_REPORT, StateFilter("*"))
async def cmd_report(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    text = await _render_report(db, message.from_user.id, message.chat.id, "month")
    await message.answer(text, reply_markup=report_period_kb("month"))


@router.message(Command("history"))
async def cmd_history(message: Message, db: Database) -> None:
    assert message.from_user is not None
    await db.ensure_user(message.from_user.id, message.chat.id)
    txs = await db.get_recent_transactions(message.from_user.id, limit=10)
    if not txs:
        await message.answer("📜 Поки що операцій немає. Запиши першу витрату або дохід!")
        return
    lines = ["📜 <b>Останні 10 операцій:</b>", ""]
    for tx in txs:
        prefix = "+" if tx["kind"] == "income" else ("🔄" if tx["kind"] == "transfer" else "-")
        dt = tx["created_at"][5:16].replace("T", " ")
        lines.append(f"• <code>{dt}</code> | {tx['label']}: <b>{prefix}{fmt_uah(tx['amount'])}</b>")
    await message.answer("\n".join(lines), reply_markup=undo_kb())


@router.message(Command("undo"))
async def cmd_undo(message: Message, db: Database) -> None:
    assert message.from_user is not None
    tx = await db.undo_last_transaction(message.from_user.id)
    if tx is None:
        await message.answer("Немає операцій для скасування.")
        return
    await message.answer(f"↩️ Скасовано: <b>{tx['label']}</b> ({fmt_uah(tx['amount'])}).")


@router.message(Command("goal"))
async def cmd_goal(message: Message, db: Database) -> None:
    assert message.from_user is not None
    await db.ensure_user(message.from_user.id, message.chat.id)
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Напиши нову суму так: <code>/goal 12000</code>")
        return
    amount = parse_amount_string(parts[1])
    if amount is None or amount < 500:
        await message.answer("Не зрозумів суму. Приклад: <code>/goal 12000</code> або <code>/goal 15к</code>")
        return
    await db.update_user_settings(message.from_user.id, goal_amount=amount)
    await message.answer(f"🎯 Оновлено ціль на телефон: <b>{fmt_uah(amount)}</b>!")


@router.message(Command("transfer"))
async def cmd_transfer(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    await db.ensure_user(message.from_user.id, message.chat.id)
    await message.answer("🔄 Обери напрямок переказу між конвертами:", reply_markup=transfer_direction_kb())


@router.message(F.text == BTN_SETTINGS, StateFilter("*"))
async def btn_settings(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    settings = await db.ensure_user(message.from_user.id, message.chat.id)
    await message.answer("⚙️ <b>Налаштування бота:</b>", reply_markup=settings_kb(settings))


# ==================== QUICK REPLY BUTTONS ====================


@router.message(F.text == BTN_NONSTOP, StateFilter("*"))
async def btn_nonstop(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("⚡️ Скільки коштував Нон Стоп?", reply_markup=preset_expense_kb("nonstop", (45, 55, 65, 75)))


@router.message(F.text == BTN_SHAWARMA, StateFilter("*"))
async def btn_shawarma(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("🌯 Скільки коштувала шавуха?", reply_markup=preset_expense_kb("shawarma", (130, 150, 170, 200)))


@router.message(F.text == BTN_PIZZA, StateFilter("*"))
async def btn_pizza(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("🍕 Скільки коштувала піца?", reply_markup=preset_expense_kb("pizza", (200, 250, 300, 350)))


@router.message(F.text == BTN_WORK, StateFilter("*"))
async def btn_work(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("💼 Скільки прилетіло за ворк у ТГ?", reply_markup=work_presets_kb())


@router.message(F.text == BTN_SCHOLARSHIP, StateFilter("*"))
async def btn_scholarship(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    assert message.from_user is not None
    settings = await db.ensure_user(message.from_user.id, message.chat.id)
    await _offer_income_split(
        message,
        db,
        message.from_user.id,
        message.chat.id,
        int(settings["scholarship_amount"]),
        "scholarship",
        "🎓 Стипендія",
    )


@router.message(F.text == BTN_OTHER_EXP, StateFilter("*"))
async def btn_other_expense(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "💸 Обери категорію витрати (або просто напиши в чат, напр. <code>120 атб</code>):",
        reply_markup=other_expense_category_kb(),
    )


# ==================== INLINE CALLBACKS ====================


@router.callback_query(F.data == "cancel")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.edit_text("Скасовано.")
    await callback.answer()


@router.callback_query(F.data.startswith("qexp:"))
async def cb_quick_expense(callback: CallbackQuery, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    _, category, raw_amt = callback.data.split(":")
    amount = int(raw_amt)
    envelope, label = CATEGORY_META.get(category, ("pleasure", "⚡️ Кайфи"))

    reply = await _commit_expense(
        db,
        callback.from_user.id,
        callback.message.chat.id,
        amount,
        envelope,
        category,
        label,
    )
    await callback.message.edit_text(reply, reply_markup=undo_kb())
    await callback.answer("Записано!")


@router.callback_query(F.data.startswith("qexp_custom:"))
async def cb_custom_expense(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None and callback.message is not None
    category = callback.data.split(":")[1]
    _, label = CATEGORY_META.get(category, ("base", "💸 Витрата"))
    await state.set_state(InputStates.waiting_custom_expense)
    await state.update_data(category=category)
    await callback.message.edit_text(f"Введи суму для <b>{label}</b> (числом, напр. <code>145</code>):")
    await callback.answer()


@router.callback_query(F.data.startswith("qwork:"))
async def cb_quick_work(callback: CallbackQuery, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    amount = int(callback.data.split(":")[1])
    await callback.message.delete()
    await _offer_income_split(
        callback.message,
        db,
        callback.from_user.id,
        callback.message.chat.id,
        amount,
        "work",
        "💼 Ворк ТГ",
    )
    await callback.answer()


@router.callback_query(F.data == "qwork_custom")
async def cb_custom_work(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.message is not None
    await state.set_state(InputStates.waiting_custom_work)
    await callback.message.edit_text("Введи суму доходу з ворку в ТГ (напр. <code>750</code> або <code>1.5к</code>):")
    await callback.answer()


@router.callback_query(F.data.startswith("split:"))
async def cb_apply_split(callback: CallbackQuery, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    _, raw_pid, mode = callback.data.split(":")
    pending = await db.pop_pending_action(int(raw_pid), callback.from_user.id)
    if pending is None:
        await callback.answer("Ця операція вже оброблена.", show_alert=True)
        return

    if mode == "cancel":
        await callback.message.edit_text("Скасовано.")
        await callback.answer()
        return

    settings = await db.ensure_user(callback.from_user.id, callback.message.chat.id)
    amount = int(pending["amount"])
    if mode == "default":
        p_d, pl_d, b_d = compute_split(
            amount,
            int(settings["split_phone_pct"]),
            int(settings["split_pleasure_pct"]),
            int(settings["split_base_pct"]),
        )
    elif mode == "fast":
        p_d, pl_d, b_d = compute_split(amount, 75, 15, 10)
    elif mode == "all_phone":
        p_d, pl_d, b_d = amount, 0, 0
    elif mode == "all_pleasure":
        p_d, pl_d, b_d = 0, amount, 0
    else:
        p_d, pl_d, b_d = 0, 0, amount

    await db.record_transaction(
        user_id=callback.from_user.id,
        kind="income",
        category=pending["category"],
        label=pending["label"],
        amount=amount,
        phone_delta=p_d,
        pleasure_delta=pl_d,
        base_delta=b_d,
    )

    balances = await db.get_balances(callback.from_user.id)
    goal_amount = int(settings["goal_amount"])
    bar = progress_bar(balances["phone"], goal_amount)
    pct = min(100, int(round(max(0, balances["phone"]) * 100 / goal_amount))) if goal_amount > 0 else 100

    lines = [
        f"✅ <b>Зараховано: {pending['label']} (+{fmt_uah(amount)})</b>",
        "",
        f"• 📱 S24 Ultra: <b>+{fmt_uah(p_d)}</b> → {fmt_uah(balances['phone'])}",
        f"• ⚡️ Кайфи: <b>+{fmt_uah(pl_d)}</b> → {fmt_uah(balances['pleasure'])}",
        f"• 🛒 База: <b>+{fmt_uah(b_d)}</b> → {fmt_uah(balances['base'])}",
    ]

    if p_d > 0:
        closer = days_impact(p_d, goal_amount, int(settings["plan_months"]))
        lines.extend(
            [
                "",
                f"<code>[{bar}]</code> <b>{pct}%</b> ({fmt_uah(balances['phone'])} / {fmt_uah(goal_amount)})",
                f"🔥 <b>S24 Ultra став ближче на {format_days(closer)}!</b>",
                f"💡 <i>Лайфхак: перекинь {fmt_uah(p_d)} одразу на Банку в Монобанку, щоб не спокушало.</i>",
            ]
        )

    await callback.message.edit_text("\n".join(lines), reply_markup=undo_kb())
    await callback.answer("Розподілено!")


@router.callback_query(F.data.startswith("amb:"))
async def cb_ambiguous_amount(callback: CallbackQuery, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    _, raw_pid, action = callback.data.split(":")
    pending = await db.pop_pending_action(int(raw_pid), callback.from_user.id)
    if pending is None:
        await callback.answer("Вже оброблено.", show_alert=True)
        return

    if action == "cancel":
        await callback.message.edit_text("Скасовано.")
        await callback.answer()
        return

    amount = int(pending["amount"])
    note = pending["label"].strip()

    if action == "pleasure":
        label = f"⚡️ {note}" if note else "⚡️ Кайфи"
        reply = await _commit_expense(
            db, callback.from_user.id, callback.message.chat.id, amount, "pleasure", "pleasure_other", label
        )
        await callback.message.edit_text(reply, reply_markup=undo_kb())
    elif action == "base":
        label = f"🛒 {note}" if note else "🛒 База"
        reply = await _commit_expense(
            db, callback.from_user.id, callback.message.chat.id, amount, "base", "base_other", label
        )
        await callback.message.edit_text(reply, reply_markup=undo_kb())
    elif action == "work":
        label = f"💼 Ворк ({note})" if note else "💼 Ворк ТГ"
        await callback.message.delete()
        await _offer_income_split(
            callback.message, db, callback.from_user.id, callback.message.chat.id, amount, "work", label
        )
    elif action == "phone_add":
        settings = await db.ensure_user(callback.from_user.id, callback.message.chat.id)
        label = f"📱 На S24 Ultra ({note})" if note else "📱 Прямо на S24 Ultra"
        await db.record_transaction(
            user_id=callback.from_user.id,
            kind="income",
            category="phone_direct",
            label=label,
            amount=amount,
            phone_delta=amount,
        )
        balances = await db.get_balances(callback.from_user.id)
        closer = days_impact(amount, int(settings["goal_amount"]), int(settings["plan_months"]))
        await callback.message.edit_text(
            f"✅ <b>+{fmt_uah(amount)}</b> прямо на <b>{settings['goal_name']}</b>!\n"
            f"Тепер у скарбничці: <b>{fmt_uah(balances['phone'])} / {fmt_uah(settings['goal_amount'])}</b>\n"
            f"🔥 Ближче до телефону на <b>{format_days(closer)}</b>!",
            reply_markup=undo_kb(),
        )
    await callback.answer()


@router.callback_query(F.data == "undo_last")
async def cb_undo_last(callback: CallbackQuery, db: Database) -> None:
    tx = await db.undo_last_transaction(callback.from_user.id)
    if tx is None:
        await callback.answer("Немає що скасовувати.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer(f"↩️ Скасовано останню операцію: <b>{tx['label']}</b> ({fmt_uah(tx['amount'])}).")
    await callback.answer("Скасовано!")


@router.callback_query(F.data == "history:show")
async def cb_history(callback: CallbackQuery, db: Database) -> None:
    assert callback.message is not None
    txs = await db.get_recent_transactions(callback.from_user.id, limit=10)
    if not txs:
        await callback.answer("Історія ще порожня.", show_alert=True)
        return
    lines = ["📜 <b>Останні 10 операцій:</b>", ""]
    for tx in txs:
        prefix = "+" if tx["kind"] == "income" else ("🔄" if tx["kind"] == "transfer" else "-")
        dt = tx["created_at"][5:16].replace("T", " ")
        lines.append(f"• <code>{dt}</code> | {tx['label']}: <b>{prefix}{fmt_uah(tx['amount'])}</b>")
    await callback.message.answer("\n".join(lines), reply_markup=undo_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("report:"))
async def cb_report_period(callback: CallbackQuery, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    period = callback.data.split(":")[1]
    text = await _render_report(db, callback.from_user.id, callback.message.chat.id, period)
    try:
        await callback.message.edit_text(text, reply_markup=report_period_kb(period))
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data == "transfer:start")
async def cb_transfer_start(callback: CallbackQuery) -> None:
    assert callback.message is not None
    await callback.message.answer("🔄 Обери напрямок переказу:", reply_markup=transfer_direction_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("transfer:dir:"))
async def cb_transfer_direction(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None and callback.message is not None
    _, _, src, dst = callback.data.split(":")
    await state.set_state(InputStates.waiting_transfer_amount)
    await state.update_data(src=src, dst=dst)
    await callback.message.edit_text(
        f"🔄 Переказ <b>{ENVELOPE_NAMES[src]} → {ENVELOPE_NAMES[dst]}</b>.\n"
        "Введи суму (напр. <code>500</code>):"
    )
    await callback.answer()


# ==================== SETTINGS CALLBACKS ====================


@router.callback_query(F.data.startswith("set:"))
async def cb_settings(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    assert callback.data is not None and callback.message is not None
    action = callback.data.split(":")[1]
    settings = await db.ensure_user(callback.from_user.id, callback.message.chat.id)

    if action == "toggle_checkin":
        new_val = 0 if int(settings["checkin_enabled"]) else 1
        updated = await db.update_user_settings(callback.from_user.id, checkin_enabled=new_val)
        await callback.message.edit_reply_markup(reply_markup=settings_kb(updated))
        await callback.answer("Вечірній чекін " + ("увімкнено 🔔" if new_val else "вимкнено 🔕"))
        return

    if action == "init_balance":
        await callback.message.edit_text(
            "💼 В який конверт додати стартову суму (те, що вже є на руках зараз)?",
            reply_markup=init_balance_envelope_kb(),
        )
        await callback.answer()
        return

    prompts = {
        "goal": (InputStates.waiting_goal_amount, "🎯 Введи нову суму цілі (напр. <code>12000</code>):"),
        "months": (InputStates.waiting_plan_months, "📆 За скільки місяців плануєш назбирати? (напр. <code>3</code>):"),
        "split": (
            InputStates.waiting_split_pcts,
            "📊 Введи 3 відсотки через пробіл: <code>S24 Кайфи База</code> (сума = 100).\nПриклад: <code>70 20 10</code> або <code>75 15 10</code>",
        ),
        "pleasure_limit": (
            InputStates.waiting_pleasure_limit,
            "⚡️ Введи місячний ліміт на Кайфи (Нон Стоп / шавуха / піца), напр. <code>1200</code>:",
        ),
        "scholarship": (
            InputStates.waiting_scholarship_amount,
            "🎓 Введи суму стипендії (напр. <code>4000</code>):",
        ),
    }
    if action in prompts:
        st, prompt = prompts[action]
        await state.set_state(st)
        await callback.message.edit_text(prompt)
    await callback.answer()


@router.callback_query(F.data.startswith("initbal:"))
async def cb_init_balance_pick(callback: CallbackQuery, state: FSMContext) -> None:
    assert callback.data is not None and callback.message is not None
    env = callback.data.split(":")[1]
    await state.set_state(InputStates.waiting_init_balance)
    await state.update_data(envelope=env)
    await callback.message.edit_text(
        f"Введи суму, яку додати до конверту <b>{ENVELOPE_NAMES[env]}</b> (напр. <code>1500</code>):"
    )
    await callback.answer()


# ==================== FSM STATE HANDLERS ====================


@router.message(InputStates.waiting_custom_expense)
async def fsm_custom_expense(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None:
        await message.answer("Напиши просто суму числом, наприклад <code>145</code> (або /status для скасування).")
        return
    data = await state.get_data()
    await state.clear()
    category = data.get("category", "base_other")
    envelope, label = CATEGORY_META.get(category, ("base", "🛒 База"))
    reply = await _commit_expense(db, message.from_user.id, message.chat.id, amount, envelope, category, label)
    await message.answer(reply, reply_markup=undo_kb())


@router.message(InputStates.waiting_custom_work)
async def fsm_custom_work(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None:
        await message.answer("Введи суму числом, наприклад <code>650</code> або <code>1.2к</code>.")
        return
    await state.clear()
    await _offer_income_split(message, db, message.from_user.id, message.chat.id, amount, "work", "💼 Ворк ТГ")


@router.message(InputStates.waiting_transfer_amount)
async def fsm_transfer_amount(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None:
        await message.answer("Введи суму числом, напр. <code>500</code>.")
        return
    data = await state.get_data()
    await state.clear()
    src = data["src"]
    dst = data["dst"]

    settings = await db.ensure_user(message.from_user.id, message.chat.id)
    deltas = {"phone_delta": 0, "pleasure_delta": 0, "base_delta": 0}
    deltas[f"{src}_delta"] = -amount
    deltas[f"{dst}_delta"] = amount

    label = f"🔄 {ENVELOPE_NAMES[src]} → {ENVELOPE_NAMES[dst]}"
    await db.record_transaction(
        user_id=message.from_user.id,
        kind="transfer",
        category="transfer",
        label=label,
        amount=amount,
        **deltas,
    )
    balances = await db.get_balances(message.from_user.id)
    extra = ""
    if dst == "phone":
        closer = days_impact(amount, int(settings["goal_amount"]), int(settings["plan_months"]))
        extra = f"\n🔥 S24 Ultra став ближче на <b>{format_days(closer)}</b>!"
    elif src == "phone":
        delay = days_impact(amount, int(settings["goal_amount"]), int(settings["plan_months"]))
        extra = f"\n⚠️ S24 Ultra відсунувся на <b>+{format_days(delay)}</b>."

    await message.answer(
        f"✅ Переказ <b>{fmt_uah(amount)}</b>: {ENVELOPE_NAMES[src]} → {ENVELOPE_NAMES[dst]}\n"
        f"• {ENVELOPE_NAMES[src]}: {fmt_uah(balances[src])}\n"
        f"• {ENVELOPE_NAMES[dst]}: {fmt_uah(balances[dst])}"
        f"{extra}",
        reply_markup=undo_kb(),
    )


@router.message(InputStates.waiting_init_balance)
async def fsm_init_balance(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None:
        await message.answer("Введи суму числом, напр. <code>1500</code>.")
        return
    data = await state.get_data()
    await state.clear()
    env = data["envelope"]
    deltas = {"phone_delta": 0, "pleasure_delta": 0, "base_delta": 0}
    deltas[f"{env}_delta"] = amount

    await db.record_transaction(
        user_id=message.from_user.id,
        kind="adjust",
        category="init_balance",
        label=f"💼 Стартовий баланс ({ENVELOPE_NAMES[env]})",
        amount=amount,
        **deltas,
    )
    balances = await db.get_balances(message.from_user.id)
    await message.answer(
        f"✅ Додано <b>+{fmt_uah(amount)}</b> у {ENVELOPE_NAMES[env]}.\n"
        f"Поточний баланс конверту: <b>{fmt_uah(balances[env])}</b>.",
        reply_markup=undo_kb(),
    )


@router.message(InputStates.waiting_goal_amount)
async def fsm_goal_amount(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None or amount < 500:
        await message.answer("Введи коректну суму, напр. <code>12000</code>.")
        return
    await state.clear()
    settings = await db.update_user_settings(message.from_user.id, goal_amount=amount)
    await message.answer(f"🎯 Нову ціль збережено: <b>{fmt_uah(amount)}</b>", reply_markup=settings_kb(settings))


@router.message(InputStates.waiting_plan_months)
async def fsm_plan_months(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    val = parse_amount_string(message.text or "")
    if val is None or not (1 <= val <= 36):
        await message.answer("Введи число місяців від 1 до 36, напр. <code>3</code>.")
        return
    await state.clear()
    settings = await db.update_user_settings(message.from_user.id, plan_months=val)
    await message.answer(f"📆 Новий план: <b>{val} міс.</b>", reply_markup=settings_kb(settings))


@router.message(InputStates.waiting_split_pcts)
async def fsm_split_pcts(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    tokens = (message.text or "").replace("/", " ").replace("%", "").split()
    try:
        nums = [int(t) for t in tokens]
    except ValueError:
        nums = []
    if len(nums) != 3 or sum(nums) != 100 or any(n < 0 for n in nums):
        await message.answer("Потрібно 3 числа, що в сумі дають 100. Приклад: <code>70 20 10</code>")
        return
    await state.clear()
    settings = await db.update_user_settings(
        message.from_user.id,
        split_phone_pct=nums[0],
        split_pleasure_pct=nums[1],
        split_base_pct=nums[2],
    )
    await message.answer(
        f"📊 Оновлено авто-розподіл: 📱 {nums[0]}% / ⚡️ {nums[1]}% / 🛒 {nums[2]}%",
        reply_markup=settings_kb(settings),
    )


@router.message(InputStates.waiting_pleasure_limit)
async def fsm_pleasure_limit(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None or amount < 100:
        await message.answer("Введи суму, напр. <code>1200</code>.")
        return
    await state.clear()
    settings = await db.update_user_settings(message.from_user.id, pleasure_monthly_limit=amount)
    await message.answer(f"⚡️ Новий ліміт на Кайфи: <b>{fmt_uah(amount)}/міс</b>", reply_markup=settings_kb(settings))


@router.message(InputStates.waiting_scholarship_amount)
async def fsm_scholarship_amount(message: Message, state: FSMContext, db: Database) -> None:
    assert message.from_user is not None
    amount = parse_amount_string(message.text or "")
    if amount is None or amount < 100:
        await message.answer("Введи суму, напр. <code>4000</code>.")
        return
    await state.clear()
    settings = await db.update_user_settings(message.from_user.id, scholarship_amount=amount)
    await message.answer(f"🎓 Сума стипендії оновлена: <b>{fmt_uah(amount)}</b>", reply_markup=settings_kb(settings))


# ==================== FREE-TEXT QUICK PARSER ====================


@router.message(F.text)
async def handle_quick_text(message: Message, db: Database) -> None:
    assert message.from_user is not None and message.text is not None
    parsed = parse_quick_message(message.text)
    if parsed is None:
        await message.answer(
            "Не зовсім зрозумів 🤔\n"
            "Кидай суму з описом, наприклад:\n"
            "• <code>55 нон</code> · <code>160 шава</code> · <code>280 піца</code>\n"
            "• <code>120 атб</code> · <code>+400 ворк</code> · <code>+4к стипа</code>\n"
            "Або тисни кнопки знизу 👇",
            reply_markup=main_menu_kb(),
        )
        return

    if parsed.kind == "income":
        await _offer_income_split(
            message,
            db,
            message.from_user.id,
            message.chat.id,
            parsed.amount,
            parsed.category,
            parsed.label,
        )
        return

    if parsed.kind == "expense":
        reply = await _commit_expense(
            db,
            message.from_user.id,
            message.chat.id,
            parsed.amount,
            parsed.envelope,
            parsed.category,
            parsed.label,
        )
        await message.answer(reply, reply_markup=undo_kb())
        return

    # Ambiguous number -> ask user in 1 tap
    await db.ensure_user(message.from_user.id, message.chat.id)
    pending_id = await db.create_pending_action(
        user_id=message.from_user.id,
        action_type="ambiguous",
        amount=parsed.amount,
        category="custom",
        label=parsed.label,
    )
    note_hint = f" ({parsed.label})" if parsed.label else ""
    await message.answer(
        f"Куди записати <b>{fmt_uah(parsed.amount)}</b>{note_hint}?",
        reply_markup=ambiguous_amount_kb(pending_id),
    )
