from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot.config import load_settings
from bot.db import Database
from bot.handlers import AccessMiddleware, router
from bot.scheduler import scheduler_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("swiryyyyfin")


async def set_bot_commands(bot: Bot) -> None:
    commands = [
        BotCommand(command="start", description="Запуск і головне меню"),
        BotCommand(command="status", description="Прогрес S24 Ultra і 3 конверти"),
        BotCommand(command="report", description="Звіт за місяць / тиждень"),
        BotCommand(command="history", description="Останні 10 операцій"),
        BotCommand(command="undo", description="Скасувати останню операцію"),
        BotCommand(command="transfer", description="Переказ між конвертами"),
        BotCommand(command="goal", description="Змінити суму цілі (напр. /goal 12000)"),
        BotCommand(command="myid", description="Мій Telegram ID"),
        BotCommand(command="help", description="Шпаргалка швидкого вводу"),
    ]
    await bot.set_my_commands(commands)


async def main() -> None:
    settings = load_settings()
    db = Database(settings.db_path, settings.tz)
    await db.connect()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    middleware = AccessMiddleware(settings.allowed_user_id)
    dp.message.middleware(middleware)
    dp.callback_query.middleware(middleware)
    dp.include_router(router)

    await set_bot_commands(bot)
    scheduler_task = asyncio.create_task(scheduler_loop(bot, db))

    logger.info(
        "Bot started! db=%s, tz=%s, allowed_user_id=%s",
        settings.db_path,
        settings.timezone_name,
        settings.allowed_user_id or "ANY (open until configured)",
    )
    try:
        await dp.start_polling(bot, db=db)
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
