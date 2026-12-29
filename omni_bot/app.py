"""
app.py — نقطه‌ی ورود Space ربات Omni (Gradio SDK)

  • یک صفحه‌ی وضعیت ساده روی «/» (Space باید یک وب‌اپ داشته باشد).
  • ربات تلگرام در یک نخ پس‌زمینه با long-polling اجرا می‌شود.
  • اگر ذخیره‌سازی یا توکن ربات خطا داشته باشد، صفحه‌ی وضعیت خطا را نشان می‌دهد
    (Space بالا می‌ماند تا علت را ببینید).

اجرا محلی:  python -m omni_bot.app   (یا python omni_bot/app.py)
"""

import asyncio
import logging
import os
import sys
import threading

# وقتی Space فایل را به‌صورت اسکریپت اجرا می‌کند، پوشه‌ی بالاتر باید در مسیر import باشد
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gradio as gr

import omni_bot.config as cfg

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("omni_bot")

STATUS = {"bot": "در حال راه‌اندازی", "error": ""}


def _run_bot():
    """اجرای حلقه‌ی asyncio ربات در نخ پس‌زمینه."""
    from omni_bot.bot import main_polling

    try:
        asyncio.run(main_polling())
        STATUS["bot"] = "متوقف شد"
    except Exception as e:  # ثبت خطا برای نمایش در صفحه‌ی وضعیت
        STATUS["bot"] = "خطا"
        STATUS["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        log.error("bot stopped: %s", STATUS["error"])


def _status_text() -> str:
    lines = [
        f"وضعیت ربات: {STATUS['bot']}",
        f"Space مدل: {cfg.OMNI_SPACE_BASE}",
    ]
    if STATUS["error"]:
        lines.append(f"خطا: {STATUS['error']}")
    return "\n".join(lines)


def build_ui():
    with gr.Blocks(title="Omni Bot") as demo:
        gr.Markdown("### ربات ویرایش تصویر (Qwen-Image 2.1 Omni)")
        status_box = gr.Textbox(label="وضعیت", value=_status_text, interactive=False, lines=3)
        gr.Button("به‌روزرسانی وضعیت").click(fn=_status_text, outputs=status_box)
    return demo


if __name__ == "__main__":
    threading.Thread(target=_run_bot, name="omni-bot", daemon=True).start()
    build_ui().launch(server_name="0.0.0.0", server_port=cfg.PORT)
