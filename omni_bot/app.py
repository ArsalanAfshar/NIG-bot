"""
app.py — نقطه‌ی ورود Space ربات Omni (Gradio SDK)

  • یک صفحه‌ی وضعیت ساده روی «/» (Space باید یک وب‌اپ داشته باشد).
  • ربات تلگرام در یک نخ پس‌زمینه با long-polling اجرا می‌شود.
  • نگهبان (watchdog): اگر حلقه‌ی ربات به هر دلیلی تمام شود، بعد از چند ثانیه
    دوباره راه‌اندازی می‌شود (ربات هیچ‌وقت بی‌صدا نمی‌خوابد).
  • keep-alive: هر ۱۵ دقیقه یک درخواست به خود Space می‌زند تا کانتینر بی‌کار
    (idle) نشود؛ این همان چیزی است که باعث می‌شد توکن/تمپلیت تازه تا
    «به‌روزرسانی وضعیت» فعال نشود.
  • صفحه‌ی وضعیت، وضعیت ذخیره‌سازی را از همان حافظه‌ی ربات می‌خواند؛ پس با
    زدن «به‌روزرسانی» می‌توانید مطمئن شوید توکن/تمپلیت تازه ثبت شده است.

اجرا محلی:  python -m omni_bot.app   (یا python omni_bot/app.py)
"""

import asyncio
import logging
import os
import sys
import threading
import time
import urllib.request

# وقتی Space فایل را به‌صورت اسکریپت اجرا می‌کند، پوشه‌ی بالاتر باید در مسیر import باشد
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ZeroGPU: بسته‌ی spaces پیش از gradio و torch وارد می‌شود تا patch مربوط به GPU اعمال شود
# (خارج از ZeroGPU این decorator بی‌اثر است و در تست‌ها/محیط محلی مشکلی ایجاد نمی‌کند).
import spaces

import gradio as gr

import omni_bot.config as cfg

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("omni_bot")


@spaces.GPU(duration=1)
def _gpu_keepalive():
    """تابع بدون استفاده؛ فقط برای اینکه ZeroGPU در زمان راه‌اندازی تشخیص دهد
    Space یک تابع decorator شده دارد (الزام ZeroGPU). هیچ GPU/quota مصرف نمی‌کند
    چون هرگز صدا زده نمی‌شود."""
    return None


# ——————————————————— وضعیت ربات ———————————————————
STATUS = {
    "bot": "در حال راه‌اندازی",
    "error": "",
    "restarts": 0,
    "since": None,        # زمان آخرین شروع موفق polling
    "store": "بارگذاری نشده",
}
STATUS_LOCK = threading.Lock()

KEEPALIVE_INTERVAL_S = float(os.environ.get("SPACE_KEEPALIVE_INTERVAL_S", "900"))
WATCHDOG_DELAY_S = 5.0


def _set_status(**kwargs):
    with STATUS_LOCK:
        STATUS.update(kwargs)


def _uptime_text() -> str:
    with STATUS_LOCK:
        since = STATUS.get("since")
    if not since:
        return "—"
    seconds = int(time.time() - since)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} ساعت و {minutes} دقیقه"
    if minutes:
        return f"{minutes} دقیقه و {secs} ثانیه"
    return f"{secs} ثانیه"


# ——————————————————— نگهبان ربات ———————————————————
async def _store_brief() -> str:
    """خلاصه‌ی وضعیت ذخیره‌سازی از حافظه‌ی ربات (بدون شمردن دوباره‌ی Dataset)."""
    from omni_bot import bot as bot_module

    store = bot_module._store
    if store is None:
        return "بارگذاری نشده"
    try:
        count = await asyncio.to_thread(store.count)
        templates = await asyncio.to_thread(store.templates)
    except Exception as e:  # noqa: BLE001 - فقط برای نمایش است
        return f"خطا: {type(e).__name__}"
    return f"توکن: {count} | تمپلیت: {len(templates)}"


async def _supervise():
    """اجرای ربات و راه‌اندازی دوباره‌ی آن در صورت تمام شدن حلقه‌ی polling."""
    from omni_bot.bot import main_polling

    while True:
        _set_status(bot="در حال راه‌اندازی", since=None)
        watcher = asyncio.create_task(_on_started())
        try:
            await main_polling()
            _set_status(bot="متوقف شد", error="")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # ثبت خطا برای نمایش در صفحه‌ی وضعیت
            _set_status(
                bot="خطا",
                error=f"{type(e).__name__}: {str(e)[:300]}",
            )
            log.error("bot stopped: %s", STATUS.get("error"))
        finally:
            watcher.cancel()
        with STATUS_LOCK:
            STATUS["restarts"] = STATUS.get("restarts", 0) + 1
        await asyncio.sleep(WATCHDOG_DELAY_S)


def _run_bot():
    """اجرای حلقه‌ی asyncio ربات در نخ پس‌زمینه."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_supervise())
    except Exception:  # noqa: BLE001 - نگهبان نباید بمیرد
        log.exception("supervisor crashed")
    finally:
        loop.close()


async def _on_started():
    # صبر تا polling واقعاً شروع شود، بعد «فعال» و زمان شروع را ثبت کن
    from omni_bot import bot as bot_module

    for _ in range(120):
        await asyncio.sleep(1)
        if bot_module.POLLING_STARTED:
            _set_status(bot="فعال ✅", error="", since=time.time(),
                        store=await _store_brief())
            return


# ——————————————————— keep-alive ———————————————————
def _keepalive_url() -> str:
    explicit = os.environ.get("SPACE_KEEPALIVE_URL")
    if explicit:
        return explicit
    host = os.environ.get("SPACE_HOST")
    if host:
        return f"https://{host}/"
    return f"http://127.0.0.1:{cfg.PORT}/"


def _keepalive_loop():
    """هر چند دقیقه یک درخواست HTTP به خود Space تا کانتینر بی‌کار نشود."""
    if KEEPALIVE_INTERVAL_S <= 0:
        return
    url = _keepalive_url()
    first = max(60.0, min(300.0, KEEPALIVE_INTERVAL_S / 3))
    time.sleep(first)
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "omni-bot-keepalive"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read(1)
            log.info("keep-alive ok: %s", url)
        except Exception as e:  # noqa: BLE001 - keep-alive نباید کرش کند
            log.info("keep-alive failed: %s: %s", type(e).__name__, e)
        time.sleep(KEEPALIVE_INTERVAL_S)


# ——————————————————— صفحه‌ی وضعیت ———————————————————
def _status_text() -> str:
    with STATUS_LOCK:
        snapshot = dict(STATUS)
    lines = [
        f"وضعیت ربات: {snapshot['bot']}",
        f"مدت اجرا: {_uptime_text()}",
        f"تعداد راه‌اندازی دوباره: {snapshot['restarts']}",
        f"ذخیره‌سازی: {snapshot['store']}",
        f"Space مدل: {cfg.OMNI_SPACE_BASE}",
    ]
    if snapshot["error"]:
        lines.append(f"خطا: {snapshot['error']}")
    return "\n".join(lines)


def _refresh():
    """به‌روزرسانی صفحه‌ی وضعیت + خواندن تازه‌ی ذخیره‌سازی در نخ جدا."""
    from omni_bot import bot as bot_module

    store = bot_module._store
    if store is not None:
        try:
            store.reload()
            count = store.count()
            templates = store.templates()
            _set_status(store=f"توکن: {count} | تمپلیت: {len(templates)}")
        except Exception as e:  # noqa: BLE001
            _set_status(store=f"خطا: {type(e).__name__}")
    return _status_text()


def build_ui():
    with gr.Blocks(title="Omni Bot") as demo:
        gr.Markdown("### ربات ویرایش تصویر (Qwen-Image 2.1 Omni)")
        status_box = gr.Textbox(label="وضعیت", value=_status_text, interactive=False, lines=6)
        gr.Button("به‌روزرسانی وضعیت").click(fn=_refresh, outputs=status_box)
        demo.load(fn=_status_text, outputs=status_box)
    return demo


if __name__ == "__main__":
    threading.Thread(target=_run_bot, name="omni-bot", daemon=True).start()
    threading.Thread(target=_keepalive_loop, name="omni-keepalive", daemon=True).start()
    build_ui().launch(server_name="0.0.0.0", server_port=cfg.PORT)
