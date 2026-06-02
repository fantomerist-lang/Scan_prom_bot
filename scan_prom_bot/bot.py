from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import datetime
from pathlib import Path

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError, RetryAfter, TelegramError, TimedOut
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from .config import Config, get_config
from .pdf_report import render_scan_report
from .scraper import ScanError, SellerScanner, extract_first_url
from .state import connect, get_setting, set_setting


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


def _config(context: ContextTypes.DEFAULT_TYPE) -> Config:
    return context.application.bot_data["config"]


def _saved_admin(config: Config) -> int | None:
    conn = connect(config.database_path)
    try:
        saved = get_setting(conn, "admin_chat_id")
    finally:
        conn.close()
    return int(saved) if saved else None


def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    if not chat:
        return False
    config = _config(context)
    return chat.id == (config.admin_chat_id or _saved_admin(config))


async def ensure_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if is_admin(update, context):
        return True
    if update.effective_message:
        await update.effective_message.reply_text(
            "Нет доступа. Этот Scan_prom_bot привязан к владельцу."
        )
    return False


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    message = update.effective_message
    if not chat or not message:
        return
    config = _config(context)
    current_admin = config.admin_chat_id or _saved_admin(config)
    if current_admin and current_admin != chat.id:
        await message.reply_text("Бот уже привязан к владельцу.")
        return
    if not current_admin:
        args = context.args or []
        if not args or args[0] != config.setup_key:
            await message.reply_text(
                "Для первого запуска отправьте /start SCAN_PROM_SETUP_KEY."
            )
            return
        conn = connect(config.database_path)
        try:
            set_setting(conn, "admin_chat_id", str(chat.id))
        finally:
            conn.close()
    await message.reply_text(
        "Scan_prom_bot готов.\n\n"
        "Отправьте ссылку на публичную витрину продавца Prom.ua. "
        "Я просканирую активный ассортимент и верну PDF с названиями, ценами, SKU и ссылками.\n\n"
        "Команды:\n"
        "/help — короткая инструкция\n"
        "/status — настройки лимитов сканирования"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_admin(update, context):
        return
    await update.effective_message.reply_text(
        "Пришлите ссылку вида:\n"
        "https://seller.prom.ua/ua/\n"
        "https://seller-domain.example/ua/product_list\n\n"
        "Также можно прислать карточку товара на https://prom.ua/ua/p...html: "
        "бот попробует определить публичную витрину продавца.\n\n"
        "В PDF попадут только активные товары, опубликованные витриной как InStock."
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_admin(update, context):
        return
    config = _config(context)
    await update.effective_message.reply_text(
        "Scan_prom_bot работает независимо.\n"
        f"Максимум страниц каталога: {config.max_catalog_pages}\n"
        f"Максимум товаров: {config.max_products}\n"
        f"Пауза между страницами: {config.request_delay_seconds:g} сек.\n"
        "Prom API: не используется\n"
        "Связь с prom_bot: отсутствует"
    )


async def _edit_progress(message, text: str) -> None:
    try:
        await message.edit_text(text, disable_web_page_preview=True)
    except TelegramError as error:
        log.debug("Could not update scan progress: %s", error)


async def _send_document(
    update: Update,
    pdf_path: Path,
    filename: str,
    retries: int = 3,
) -> None:
    chat_id = update.effective_chat.id
    for attempt in range(1, retries + 1):
        try:
            await update.effective_chat.send_action(ChatAction.UPLOAD_DOCUMENT)
            with pdf_path.open("rb") as document:
                await update.effective_message.reply_document(
                    document=document,
                    filename=filename,
                    caption=filename,
                )
            return
        except RetryAfter as error:
            await asyncio.sleep(float(getattr(error, "retry_after", 3) or 3) + 0.5)
        except (TimedOut, NetworkError):
            if attempt >= retries:
                raise
            await asyncio.sleep(1.5 * attempt)


async def scan_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_admin(update, context):
        return
    message = update.effective_message
    url = extract_first_url(message.text or "")
    if not url:
        await message.reply_text("Отправьте ссылку на публичную витрину продавца Prom.ua.")
        return

    lock: asyncio.Lock = context.application.bot_data["scan_lock"]
    if lock.locked():
        await message.reply_text("Сейчас уже выполняется сканирование. Дождитесь PDF.")
        return

    async with lock:
        progress = await message.reply_text(
            "Начинаю сканирование публичной витрины Prom.ua..."
        )
        config = _config(context)
        scanner = SellerScanner(
            max_pages=config.max_catalog_pages,
            max_products=config.max_products,
            request_delay_seconds=config.request_delay_seconds,
            request_timeout_seconds=config.request_timeout_seconds,
        )
        loop = asyncio.get_running_loop()

        def on_progress(page_number: int, product_count: int) -> None:
            if page_number == 1 or page_number % 5 == 0:
                asyncio.run_coroutine_threadsafe(
                    _edit_progress(
                        progress,
                        "Сканирую публичную витрину Prom.ua...\n"
                        f"Обработано страниц: {page_number}\n"
                        f"Найдено активных товаров: {product_count}",
                    ),
                    loop,
                )

        try:
            scan = await asyncio.to_thread(scanner.scan, url, on_progress)
            await _edit_progress(
                progress,
                "Сканирование завершено.\n"
                f"Продавец: {scan.seller_name}\n"
                f"Активных товаров: {len(scan.products)}\n"
                "Собираю PDF...",
            )
            with tempfile.TemporaryDirectory(prefix="scan-prom-bot-") as temp_dir:
                pdf_path = Path(temp_dir) / "scan-prom-report.pdf"
                await asyncio.to_thread(render_scan_report, scan, pdf_path)
                timestamp = datetime.now().strftime("%Y%m%d-%H%M")
                filename = f"scan-prom-report-{timestamp}.pdf"
                await _send_document(update, pdf_path, filename)
        except ScanError as error:
            log.warning("Seller scan failed: %s", error)
            await _edit_progress(progress, f"Не удалось выполнить сканирование:\n{error}")
        except Exception as error:
            log.exception("Unexpected seller scan failure")
            await _edit_progress(
                progress,
                "Не удалось выполнить сканирование из-за внутренней ошибки. "
                "Проверьте логи Railway.",
            )


def main() -> None:
    config = get_config()
    connect(config.database_path).close()
    app = Application.builder().token(config.telegram_token).build()
    app.bot_data["config"] = config
    app.bot_data["scan_lock"] = asyncio.Lock()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, scan_link))
    app.run_polling(allowed_updates=Update.ALL_TYPES)

