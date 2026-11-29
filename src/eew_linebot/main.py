"""程式進入點：啟動 ngrok（選用）、EEW 監聽任務與 web server。"""

from __future__ import annotations

import asyncio
import logging
import os

from hypercorn.asyncio import serve
from hypercorn.config import Config as HypercornConfig
from hypercorn.middleware import AsyncioWSGIMiddleware

from .app import create_app
from .config import Settings
from .eew_client import EEWClient
from .michelin import MichelinClient, MichelinService
from .monitor import AlertMonitor
from .notifier import LineNotifier, PushRouter
from .subscribers import SubscriberStore
from .telegram import TelegramBot

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()

    if os.environ.get("NGROK_AUTHTOKEN"):
        import ngrok

        listener = ngrok.forward(settings.port, authtoken_from_env=True)
        logger.info("ngrok url: %s", listener.url())

    asyncio.run(run(settings))


async def run(settings: Settings) -> None:
    store = SubscriberStore(settings.data_file).load()
    line_notifier = LineNotifier(settings.channel_access_token)

    michelin = None
    if settings.ouyang_mcp_key:
        michelin = MichelinService(MichelinClient(settings.ouyang_mcp_key, settings.ouyang_mcp_url))
        logger.info("michelin availability enabled (%s)", settings.ouyang_mcp_url)
    else:
        logger.info("OUYANG_MCP_KEY not set, michelin availability disabled")

    telegram_bot = None
    if settings.telegram_bot_token:
        telegram_bot = TelegramBot(settings.telegram_bot_token, store, michelin)
        logger.info("telegram bot enabled")
    else:
        logger.info("TELEGRAM_BOT_TOKEN not set, telegram bot disabled")

    router = PushRouter(line_notifier, telegram_bot)
    monitor = AlertMonitor(settings, store, router, EEWClient(settings))
    flask_app = create_app(settings, store, michelin)

    tasks = [
        asyncio.create_task(monitor.watch(region), name=f"watch-{region}")
        for region in settings.regions
    ]
    if telegram_bot is not None:
        tasks.append(asyncio.create_task(telegram_bot.poll(), name="telegram-poll"))
    if settings.develop_user_id:
        tasks.append(asyncio.create_task(monitor.send_startup_test(settings.develop_user_id)))

    server_config = HypercornConfig()
    server_config.bind = [f"0.0.0.0:{settings.port}"]
    try:
        await serve(AsyncioWSGIMiddleware(flask_app), server_config)
    finally:
        for task in tasks:
            task.cancel()
        await line_notifier.close()
        if telegram_bot is not None:
            await telegram_bot.close()


if __name__ == "__main__":
    main()
