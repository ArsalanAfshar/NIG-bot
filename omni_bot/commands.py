"""
commands.py — متن‌ها و منطق خالص دستورات (بدون وابستگی به تلگرام؛ قابل تست)

قوانین نمایش:
  • کاربر عادی فقط راهنمای ساده را می‌بیند؛ هیچ دستور مدیریتی در متن یا منو نیست.
  • هر خط با نشانه‌ی جهت راست‌به‌چپ (RLM) شروع می‌شود تا خطوط فارسی درست چیده شوند.
  • از Markdown استفاده نمی‌شود (در تلگرام به صورت متن خام نشان داده می‌شود).
"""

from typing import List, Optional, Tuple

from omni_bot import settings as S
from omni_bot.store import mask

RLM = "\u200f"


def _rtl(lines: List[str]) -> str:
    return "\n".join(RLM + line for line in lines)


USER_HELP = _rtl([
    "سلام! 👋",
    "یک عکس بفرستید، سپس یکی از حالت‌های زیر را انتخاب کنید:",
    "• یکی از تمپلیت‌های آماده",
    "• یا پرامپت دلخواه خودتان",
])

ADMIN_HELP = _rtl([
    "بخش مدیریت:",
    "/tokens  فهرست توکن‌ها و سهمیه",
    "/addtoken <توکن>  افزودن یک توکن",
    "/addtokens  افزودن چند توکن (هر خط یکی)",
    "/deltoken <شماره>  حذف توکن",
    "/templates  فهرست تمپلیت‌ها",
    "/template_add <عنوان> | <پرامپت>  افزودن تمپلیت",
    "/template_del <شماره>  حذف تمپلیت",
    "/settings  نمایش تنظیمات ساخت تصویر",
    "/set <کلید> <مقدار>  تغییر تنظیم (مثال: /set size 2:3)",
    "/reset_settings  برگرداندن تنظیمات به پیش‌فرض",
    "/status  وضعیت سرویس",
])

USER_COMMANDS = [("start", "شروع"), ("help", "راهنما")]
ADMIN_COMMANDS = USER_COMMANDS + [
    ("tokens", "فهرست توکن‌ها"),
    ("addtoken", "افزودن توکن"),
    ("addtokens", "افزودن چند توکن"),
    ("deltoken", "حذف توکن"),
    ("templates", "فهرست تمپلیت‌ها"),
    ("template_add", "افزودن تمپلیت"),
    ("template_del", "حذف تمپلیت"),
    ("settings", "تنظیمات ساخت تصویر"),
    ("set", "تغییر تنظیم"),
    ("reset_settings", "بازنشانی تنظیمات"),
    ("status", "وضعیت سرویس"),
    ("admin", "ورود مدیر"),
]
ADMIN_ONLY_CMDS = {
    "tokens", "addtoken", "addtokens", "deltoken",
    "templates", "template_add", "template_del",
    "settings", "set", "reset_settings", "status",
}


def help_for(is_admin: bool) -> str:
    return USER_HELP + ("\n\n" + ADMIN_HELP if is_admin else "")


def parse_template_args(args: str) -> Optional[Tuple[str, str]]:
    """«عنوان | پرامپت» را به (عنوان، پرامپت) تبدیل می‌کند؛ اگر نامعتبر باشد None."""
    if "|" not in args:
        return None
    title, prompt = (x.strip() for x in args.split("|", 1))
    if not title or not prompt:
        return None
    if len(title) > 40 or len(prompt) > 1000:
        return None
    return title, prompt


def format_tokens(items: List[dict], count: int) -> str:
    if count == 0:
        return _rtl(["هنوز توکنی ثبت نشده است."])
    lines = [f"تعداد توکن‌ها: {count}"]
    for item in items:
        lines.append(f"{item['id']}. {item['mask']}")
    return _rtl(lines)


def format_templates(templates: List[dict]) -> str:
    if not templates:
        return _rtl(["هنوز تمپلیتی ثبت نشده است.", "با /template_add عنوان | پرامپت اضافه کنید."])
    lines = ["تمپلیت‌ها:"]
    for t in templates:
        lines.append(f"{t['id']}. {t['title']}")
    return _rtl(lines)


def mask_for_display(token: str) -> str:
    return mask(token)


# ——————————————— تنظیمات ساخت تصویر ———————————————
_SETTING_LABELS = {
    "size": "نسبت تصویر (size)",
    "steps": "تعداد step",
    "cfg": "CFG",
    "negative": "پرامپت منفی",
    "seed": "seed",
}

_SIZE_LABELS = {
    "auto": "خودکار (نزدیک‌ترین نسبت به عکس ورودی)",
    "1:1": "مربع ۱:۱",
    "2:3": "عمودی ۲:۳",
    "3:2": "افقی ۳:۲",
    "9:16": "عمودی ۹:۱۶",
    "16:9": "افقی ۱۶:۹",
}


def parse_set_args(args: str) -> Optional[Tuple[str, str]]:
    """«کلید مقدار» را به (کلید، مقدار) تبدیل می‌کند. مقدار می‌تواند فاصله داشته باشد."""
    parts = (args or "").strip().split(maxsplit=1)
    if len(parts) < 2:
        return None
    key = S.canonical_key(parts[0])
    value = parts[1].strip()
    if not key or not value:
        return None
    return key, value


def _show_value(key: str, value: str) -> str:
    if key == "size":
        return _SIZE_LABELS.get(value, value)
    if key == "steps":
        return "پیش‌فرض حالت (سریع ۸ / کیفیت ۳۵)" if value == "default" else value
    if key == "cfg":
        return "پیش‌فرض حالت (سریع ۱ / کیفیت ۵)" if value == "default" else value
    if key == "negative":
        return "پیش‌فرض" if value == "default" else value
    if key == "seed":
        return "تصادفی (هر بار تازه)" if value == "random" else value
    return value


def format_settings(stored: Optional[dict]) -> str:
    current = S.normalize(stored)
    lines = ["تنظیمات فعلی ساخت تصویر:"]
    for key in S.SETTING_KEYS:
        lines.append(f"• {_SETTING_LABELS[key]}: {_show_value(key, current[key])}")
    lines.append("")
    lines.append("تغییر: /set <کلید> <مقدار>")
    lines.append("مثال‌ها:")
    lines.append("/set size auto   یا   /set size 2:3")
    lines.append("/set steps 12   یا   /set steps default")
    lines.append("/set cfg 4.5   یا   /set cfg default")
    lines.append("/set negative deformed, blurry   یا   /set negative default")
    lines.append("/set seed random   یا   /set seed 12345")
    lines.append("سایزها: auto, 1:1, 2:3, 3:2, 9:16, 16:9")
    return _rtl(lines)
