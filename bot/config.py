from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    bot_token: str
    allowed_user_id: int | None
    timezone_name: str
    db_path: Path

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)


def load_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Не знайдено BOT_TOKEN у файлі .env. Скопіюй .env.example у .env і встав токен від @BotFather."
        )

    raw_allowed = os.getenv("ALLOWED_USER_ID", "").strip()
    allowed_user_id: int | None = None
    if raw_allowed:
        try:
            allowed_user_id = int(raw_allowed)
        except ValueError as exc:
            raise RuntimeError("ALLOWED_USER_ID має бути цілим числом (твій Telegram user ID).") from exc

    tz_name = os.getenv("TIMEZONE", "Europe/Kyiv").strip() or "Europe/Kyiv"
    # Validate timezone immediately at startup
    ZoneInfo(tz_name)

    raw_db = os.getenv("DB_PATH", str(BASE_DIR / "data" / "swiryyyykh.db")).strip()
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    return Settings(
        bot_token=token,
        allowed_user_id=allowed_user_id,
        timezone_name=tz_name,
        db_path=db_path,
    )
