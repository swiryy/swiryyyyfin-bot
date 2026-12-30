from __future__ import annotations

import re
from dataclasses import dataclass

AMOUNT_RE = re.compile(
    r"(?P<sign>[+-])?\s*(?P<num>\d+(?:[.,]\d+)?)\s*(?P<mult>[кk])?(?![a-zа-яіїєґ0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedEntry:
    kind: str  # "income" | "expense" | "ambiguous"
    amount: int
    envelope: str  # "phone" | "pleasure" | "base" | "split" | "unknown"
    category: str
    label: str


INCOME_KEYWORDS: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("стипа", "стіпа", "стипенд", "стіпенд", "універ", "коледж"),
        "scholarship",
        "🎓 Стипендія",
    ),
    (
        ("ворк", "work", "тг", "tg", "замовлення", "клієнт", "виплата", "підробіт", "зп", "зарплат"),
        "work",
        "💼 Ворк ТГ",
    ),
    (
        ("подар", "батьк", "мама", "тато", "кешбек", "дохід", "прихід", "плюс"),
        "other_income",
        "💰 Інший дохід",
    ),
]

EXPENSE_KEYWORDS: list[tuple[tuple[str, ...], str, str, str]] = [
    (
        ("нон", "нс", "nonstop", "non-stop", "енергос", "енергет", "редбул", "redbull", "монстер", "monster", "берн", "burn", "пітбуль", "pitbull", "рево", "revo", "блєк"),
        "pleasure",
        "nonstop",
        "⚡️ Нон Стоп",
    ),
    (
        ("шава", "шавух", "шаурм", "кебаб", "донер", "лаваш"),
        "pleasure",
        "shawarma",
        "🌯 Шавуха",
    ),
    (
        ("піца", "пица", "піц", "пиц", "pizza", "домінос", "dominos"),
        "pleasure",
        "pizza",
        "🍕 Піца",
    ),
    (
        ("кава", "кофе", "лате", "капуч", "мак", "mcd", "кфс", "kfc", "бургер", "суші", "роли", "чіпс", "чипс", "солод", "шоколад", "морозив", "кола", "пепсі", "фанта", "кайф", "кіно", "кальян", "бар", "пиво", "снек", "круасан", "хотдог"),
        "pleasure",
        "pleasure_other",
        "⚡️ Кайфи",
    ),
    (
        ("атб", "сільпо", "сильпо", "аврора", "фора", "продукт", "їжа", "еда", "хліб", "вода", "магаз", "супермаркет", "торба", "велес", "арсен"),
        "base",
        "groceries",
        "🛒 Продукти",
    ),
    (
        ("маршрут", "автобус", "тролейб", "проїзд", "проезд", "таксі", "такси", "уклон", "uklon", "болт", "bolt", "квиток", "поїзд"),
        "base",
        "transport",
        "🚌 Проїзд",
    ),
    (
        ("зв'язок", "звязок", "київстар", "водафон", "лайф", "lifecell", "інтернет", "инет", "інет", "аптек", "ліки", "гуртож", "кварт", "комунал", "стриж", "перукар", "база", "побут", "одяг"),
        "base",
        "base_other",
        "🛒 База",
    ),
]


def parse_amount_string(text: str) -> int | None:
    """Parse a standalone amount like '4000', '1.5к', '55 грн'."""
    match = AMOUNT_RE.search(text.strip())
    if not match:
        return None
    raw_num = match.group("num").replace(",", ".")
    value = float(raw_num)
    if match.group("mult"):
        value *= 1000.0
    amount = int(round(value))
    return amount if amount > 0 else None


def parse_quick_message(text: str) -> ParsedEntry | None:
    """Parse quick messages like '55 нон', '160 шава', '+400 ворк', '+4к стипа', '55'."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return None

    match = AMOUNT_RE.search(cleaned)
    if not match:
        return None

    sign = match.group("sign")
    raw_num = match.group("num").replace(",", ".")
    value = float(raw_num)
    if match.group("mult"):
        value *= 1000.0
    amount = int(round(value))
    if amount <= 0 or amount > 10_000_000:
        return None

    note = (cleaned[: match.start()] + " " + cleaned[match.end() :]).strip()
    note = re.sub(r"\b(грн|uah|₴)\b", "", note, flags=re.IGNORECASE).strip()
    lower_note = note.lower()

    # 1. Explicit '+' or income keyword (unless explicit '-')
    if sign != "-":
        for keywords, category, default_label in INCOME_KEYWORDS:
            if any(kw in lower_note for kw in keywords):
                label = default_label if not note or len(note) <= 14 else f"{default_label} ({note[:24]})"
                return ParsedEntry(
                    kind="income",
                    amount=amount,
                    envelope="split",
                    category=category,
                    label=label,
                )

    if sign == "+":
        label = f"💰 {note[:28]}" if note else "💰 Дохід"
        return ParsedEntry(
            kind="income",
            amount=amount,
            envelope="split",
            category="other_income",
            label=label,
        )

    # 2. Expense keywords
    for keywords, envelope, category, default_label in EXPENSE_KEYWORDS:
        if any(kw in lower_note for kw in keywords):
            # Preserve custom detail if user wrote something specific in pleasure_other/base_other
            if category in ("pleasure_other", "base_other") and note:
                emoji = "⚡️" if envelope == "pleasure" else "🛒"
                label = f"{emoji} {note[:28]}"
            else:
                label = default_label
            return ParsedEntry(
                kind="expense",
                amount=amount,
                envelope=envelope,
                category=category,
                label=label,
            )

    # 3. Explicit '-' with custom note -> default to base or pleasure?
    if sign == "-":
        label = f"💸 {note[:28]}" if note else "💸 Витрата"
        return ParsedEntry(
            kind="expense",
            amount=amount,
            envelope="base",
            category="base_other",
            label=label,
        )

    # 4. Number with unknown text -> ask user to pick envelope, keeping note
    if note:
        return ParsedEntry(
            kind="ambiguous",
            amount=amount,
            envelope="unknown",
            category="custom",
            label=note[:28],
        )

    # 5. Pure number -> ask user with quick buttons
    return ParsedEntry(
        kind="ambiguous",
        amount=amount,
        envelope="unknown",
        category="custom",
        label="",
    )
