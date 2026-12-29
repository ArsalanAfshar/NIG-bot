"""
commands.py — متن‌ها و منطق خالص دستورات (بدون وابستگی به تلگرام؛ قابل تست)

قوانین نمایش:
  • کاربر عادی فقط راهنمای ساده را می‌بیند؛ هیچ دستور مدیریتی در متن یا منو نیست.
  • هر خط با نشانه‌ی جهت راست‌به‌چپ (RLM) شروع می‌شود تا خطوط فارسی درست چیده شوند.
  • از Markdown استفاده نمی‌شود (در تلگرام به صورت متن خام نشان داده می‌شود).
"""

from typing import List, Optional, Tuple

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
    ("status", "وضعیت سرویس"),
    ("admin", "ورود مدیر"),
]
ADMIN_ONLY_CMDS = {
    "tokens", "addtoken", "addtokens", "deltoken",
    "templates", "template_add", "template_del", "status",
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
