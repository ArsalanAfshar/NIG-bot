"""
commands.py — متن‌ها و منطق خالص دستورات و دکمه‌ها (بدون وابستگی به تلگرام؛ قابل تست)

قوانین نمایش:
  • کاربر عادی فقط راهنمای ساده را می‌بیند؛ هیچ دکمه/متن مدیریتی ندارد.
  • متن‌ها با parse_mode=HTML در تلگرام فرستاده می‌شوند؛ پس هر مقدار ورودی
    (عنوان تمپلیت، پرامپت، خطا و…) باید با esc() فرار داده شود.
  • از Markdown (** یا `) استفاده نمی‌شود.
  • هر خط با نشانه‌ی جهت راست‌به‌چپ (RLM) شروع می‌شود تا خطوط فارسی درست چیده شوند.
  • دکمه‌ها به‌صورت List[List[Tuple[label, callback_data]]] ساخته می‌شوند و
    bot.py آن‌ها را به InlineKeyboardMarkup تبدیل می‌کند.
"""

import html
from typing import List, Optional, Tuple

from omni_bot import settings as S
from omni_bot.store import mask

RLM = "\u200f"

Rows = List[List[Tuple[str, str]]]


def rtl(lines: List[str]) -> str:
    """هر خط را با RLM شروع می‌کند تا در تلگرام درست چیده شود."""
    return "\n".join(RLM + line for line in lines)


# نام قدیمی (برای سازگاری با کدهای قبلی)
_rtl = rtl


def esc(text) -> str:
    """فرار دادن متن برای parse_mode=HTML تلگرام."""
    return html.escape(str(text), quote=False)


def b(text) -> str:
    return f"<b>{text}</b>"


# ——————————————— پیام‌های کاربر عادی ———————————————
USER_HELP = rtl([
    b("✨ سلام!"),
    "من عکست رو با هوش مصنوعی ویرایش می‌کنم.",
    "📸 یک عکس بفرست تا شروع کنیم.",
])

PHOTO_READY = rtl([
    b("🖼 عکس دریافت شد!"),
    "یکی از گزینه‌های زیر رو انتخاب کن:",
])

PHOTO_NO_TEMPLATES = rtl([
    b("🖼 عکس دریافت شد!"),
    "✍️ پرامپتت رو بنویس تا ویرایش کنم:",
])

ASK_PROMPT = rtl(["✍️ پرامپتت رو بنویس — فارسی یا انگلیسی:"])
ASK_MODE = rtl([b("🎛 حالت ساخت رو انتخاب کن:")])
STATUS_GENERATING = rtl(["⏳ در حال ساخت تصویر…"])
RESULT_CAPTION = rtl([b("✅ تصویر آماده شد!")])

ERR_GENERIC = rtl(["😔 ساخت تصویر انجام نشد.", "یک بار دیگه امتحان کن."])
ERR_NO_QUOTA = rtl(["⏳ سهمیه‌ی امروز تمام شد.", "بعد از ریست شدن سهمیه دوباره امتحان کن."])
ERR_NO_TOKENS = rtl(["😔 هنوز توکنی ثبت نشده."])
ERR_DOWNLOAD = rtl(["😔 دریافت عکس انجام نشد.", "یک بار دیگه بفرست."])
NEED_IMAGE = rtl(["📸 اول یک عکس بفرست."])
NEED_IMAGE_AGAIN = rtl(["لطفاً دوباره عکس و پرامپت را بفرست."])
PROMPT_EMPTY = rtl(["پرامپت خالی است. دوباره بنویس."])
STALE_TEMPLATE = rtl(["این تمپلیت دیگر وجود ندارد. دوباره عکس را بفرست."])
START_WITH_IMAGE = rtl(["📸 برای شروع یک عکس بفرست."])

# ——————————————— پیام‌های مدیریتی ———————————————
ADMIN_HELP = rtl([
    b("🛠 پنل مدیریت"),
    "برای باز کردن پنل با دکمه‌ها: /admin",
    "دستورها هم کار می‌کنند:",
    "/settings  تنظیمات ساخت",
    "/tokens  توکن‌ها",
    "/templates  تمپلیت‌ها",
    "/status  وضعیت",
    "/set &lt;کلید&gt; &lt;مقدار&gt;",
    "/reset_settings",
])

USER_COMMANDS = [("start", "شروع"), ("help", "راهنما")]
ADMIN_COMMANDS = USER_COMMANDS + [
    ("admin", "پنل مدیریت"),
    ("tokens", "توکن‌ها"),
    ("addtoken", "افزودن توکن"),
    ("addtokens", "افزودن چند توکن"),
    ("deltoken", "حذف توکن"),
    ("templates", "تمپلیت‌ها"),
    ("template_add", "افزودن تمپلیت"),
    ("template_del", "حذف تمپلیت"),
    ("settings", "تنظیمات ساخت"),
    ("set", "تغییر تنظیم"),
    ("reset_settings", "بازنشانی تنظیمات"),
    ("status", "وضعیت"),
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


def mask_for_display(token: str) -> str:
    return mask(token)


# ——————————————— برچسب‌های تنظیمات ———————————————
_SIZE_LABELS = {
    "auto": "خودکار (از خود عکس)",
    "1:1": "مربع ۱:۱",
    "2:3": "عمودی ۲:۳",
    "3:2": "افقی ۳:۲",
    "9:16": "عمودی ۹:۱۶",
    "16:9": "افقی ۱۶:۹",
}
_SIZE_SHORT = {
    "auto": "خودکار",
    "1:1": "۱:۱",
    "2:3": "۲:۳",
    "3:2": "۳:۲",
    "9:16": "۹:۱۶",
    "16:9": "۱۶:۹",
}
SIZE_ORDER = ("auto", "1:1", "2:3", "3:2", "9:16", "16:9")


def size_label(value: str) -> str:
    return _SIZE_LABELS.get(value, value)


def steps_label(value: str) -> str:
    if value == "default":
        return "پیش‌فرض (سریع ۸ / کیفیت ۳۵)"
    return value


def cfg_label(value: str) -> str:
    if value == "default":
        return "پیش‌فرض (سریع ۱ / کیفیت ۵)"
    return value


def negative_label(value: str) -> str:
    if value == "default":
        return "پیش‌فرض"
    text = value if len(value) <= 32 else value[:31] + "…"
    return esc(text)


def seed_label(value: str) -> str:
    return "تصادفی" if value == "random" else value


# ——————————————— دکمه‌های مسیر کاربر ———————————————
def template_rows(templates: List[dict]) -> Rows:
    """دکمه‌ی هر تمپلیت + دکمه‌ی پرامپت دلخواه."""
    rows: Rows = [[(t["title"], f"tpl:{t['id']}")] for t in templates]
    rows.append([("✍️ پرامپت دلخواه", "custom")])
    return rows


def mode_rows() -> Rows:
    return [[("⚡ سریع", "mode:turbo"), ("🎯 کیفیت بالاتر", "mode:quality")]]


# ——————————————— متن و دکمه‌های پنل مدیریت ———————————————
def admin_panel_rows() -> Rows:
    return [[("🛠 پنل مدیریت", "ap")]]


def panel_text(count_tokens: int, count_templates: int, stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🛠 پنل مدیریت"),
        "",
        f"🎫 توکن‌ها: {count_tokens}    📋 تمپلیت‌ها: {count_templates}",
        "",
        f"🖼 نسبت تصویر: {size_label(st['size'])}",
        f"🔧 Step: {steps_label(st['steps'])}",
        f"🎚 CFG: {cfg_label(st['cfg'])}",
        f"🚫 پرامپت منفی: {negative_label(st['negative'])}",
        f"🎲 Seed: {seed_label(st['seed'])}",
    ])


def panel_rows() -> Rows:
    return [
        [("⚙️ تنظیمات ساخت", "ast"), ("📊 وضعیت", "as")],
        [("🎫 توکن‌ها", "tk"), ("📋 تمپلیت‌ها", "tl")],
    ]


def settings_text(stored_settings: Optional[dict]) -> str:
    """صفحه‌ی اصلی تنظیمات: خلاصه‌ی هر بخش + راهنمای کوتاه."""
    st = S.normalize(stored_settings)
    return rtl([
        b("⚙️ تنظیمات ساخت تصویر"),
        "",
        f"🖼 نسبت تصویر: {size_label(st['size'])}",
        f"🔧 تعداد Step: {steps_label(st['steps'])}",
        f"🎚 CFG: {cfg_label(st['cfg'])}",
        f"🚫 پرامپت منفی: {negative_label(st['negative'])}",
        f"🎲 Seed: {seed_label(st['seed'])}",
        "",
        "هر بخش دکمه‌ی خودش را دارد؛ روی همان بزن:",
    ])


def _short(value: str) -> str:
    return "پیش‌فرض" if value == "default" else value


def settings_rows(stored_settings: Optional[dict]) -> Rows:
    """دکمه‌ی ورود به هر بخش؛ مقدار فعلی روی خود دکمه نوشته شده."""
    st = S.normalize(stored_settings)
    return [
        [
            (f"🖼 نسبت: {_SIZE_SHORT.get(st['size'], st['size'])}", "sz"),
            (f"🔧 Step: {_short(st['steps'])}", "st"),
        ],
        [
            (f"🎚 CFG: {_short(st['cfg'])}", "cf"),
            ("🚫 پرامپت منفی", "ng"),
        ],
        [
            (f"🎲 Seed: {seed_label(st['seed'])}", "sd"),
            ("♻️ بازنشانی همه", "sr"),
        ],
        [("↩️ پنل مدیریت", "ap")],
    ]


# ——————————————— صفحه‌ی «نسبت تصویر» ———————————————
def size_text(stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🖼 نسبت تصویر خروجی"),
        "",
        f"فعلی: {size_label(st['size'])}",
        "",
        "«خودکار» یعنی نزدیک‌ترین نسبت به خود عکس ورودی انتخاب شود.",
        "برای تغییر، یکی از دکمه‌های زیر را بزن:",
    ])


def size_rows(stored_settings: Optional[dict]) -> Rows:
    st = S.normalize(stored_settings)
    row = [
        (("✓ " if st["size"] == code else "") + _SIZE_SHORT[code], f"sz:c:{code}")
        for code in SIZE_ORDER
    ]
    return [row[:3], row[3:], [("↩️ تنظیمات", "ast")]]


# ——————————————— صفحه‌ی «تعداد Step» ———————————————
STEP_PRESETS = ("4", "8", "12", "20", "30", "35", "50")


def steps_text(stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🔧 تعداد Step (مرحله‌ی ساخت)"),
        "",
        f"فعلی: {steps_label(st['steps'])}",
        "",
        "Step یعنی مدل چند مرحله تصویر را پاک‌سازی کند:",
        "• بیشتر → جزئیات بهتر، ولی کندتر و مصرف سهمیه بیشتر",
        "• کمتر → سریع‌تر",
        "پیشنهاد: حالت سریع ۸ | حالت کیفیت ۳۵   (محدوده ۱ تا ۵۰)",
        "",
        "با ➖/➕ یا دکمه‌ی «✏️ عدد دلخواه» عدد دقیق را وارد کن:",
    ])


def steps_rows(stored_settings: Optional[dict]) -> Rows:
    st = S.normalize(stored_settings)
    presets = [
        (("✓ " if st["steps"] == v else "") + v, f"st:s:{v}") for v in STEP_PRESETS
    ]
    return [
        presets[:4],
        presets[4:],
        [("➖", "st:-"), ("✏️ عدد دلخواه", "st:e"), ("➕", "st:+")],
        [("↺ پیش‌فرض", "st:d"), ("↩️ تنظیمات", "ast")],
    ]


# ——————————————— صفحه‌ی «CFG» ———————————————
CFG_PRESETS = ("1", "2", "3", "4", "5", "6", "8", "10")


def cfg_text(stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🎚 CFG — میزان پیروی از پرامپت"),
        "",
        f"فعلی: {cfg_label(st['cfg'])}",
        "",
        "CFG (Classifier-Free Guidance) یعنی مدل چقدر به متن پرامپت بچسبد:",
        "• عدد کمتر → آزادی و خلاقیت بیشتر مدل (ممکن است از پرامپت فاصله بگیرد)",
        "• عدد بیشتر → چسبیدن دقیق‌تر به پرامپت (ممکن است تصویر سفت/مصنوعی شود)",
        "در حالت «سریع» ۱ و در حالت «کیفیت بالا» ۵ خوب است.   (محدوده ۱ تا ۱۰)",
        "",
        "با ➖/➕ یا دکمه‌ی «✏️ عدد دلخواه» عدد دقیق را وارد کن:",
    ])


def cfg_rows(stored_settings: Optional[dict]) -> Rows:
    st = S.normalize(stored_settings)
    presets = [
        (("✓ " if st["cfg"] == v else "") + v, f"cf:s:{v}") for v in CFG_PRESETS
    ]
    return [
        presets[:4],
        presets[4:],
        [("➖ ۰.۵", "cf:-"), ("✏️ عدد دلخواه", "cf:e"), ("➕ ۰.۵", "cf:+")],
        [("↺ پیش‌فرض", "cf:d"), ("↩️ تنظیمات", "ast")],
    ]


# ——————————————— صفحه‌ی «پرامپت منفی» ———————————————
def negative_text(stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🚫 پرامپت منفی"),
        "",
        f"فعلی: {negative_label(st['negative'])}",
        "",
        "چیزهایی که نمی‌خواهی در تصویر باشند را اینجا بنویس",
        "(مثال: blurry, extra fingers, text).",
        "این تنظیم فقط در حالت «کیفیت بالا» اثر دارد.",
    ])


def negative_rows(stored_settings: Optional[dict]) -> Rows:
    st = S.normalize(stored_settings)
    edit_label = "✏️ تغییر متن" if st["negative"] != "default" else "✏️ نوشتن متن"
    return [
        [(edit_label, "ng:e"), ("🚫 پیش‌فرض", "ng:d")],
        [("↩️ تنظیمات", "ast")],
    ]


# ——————————————— صفحه‌ی «Seed» ———————————————
def seed_text(stored_settings: Optional[dict]) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("🎲 Seed (بذر تصادفی)"),
        "",
        f"فعلی: {seed_label(st['seed'])}",
        "",
        "«تصادفی» یعنی هر بار یک نتیجه‌ی تازه.",
        "«ثابت» یعنی هر بار دقیقاً همان تصویر (برای تکرار همان نتیجه).",
    ])


def seed_rows(stored_settings: Optional[dict]) -> Rows:
    st = S.normalize(stored_settings)
    seed_random = st["seed"] == "random"
    return [
        [
            ("✓ 🎲 تصادفی" if seed_random else "🎲 تصادفی", "sd:r"),
            ("✓ 🔢 ثابت" if not seed_random else "🔢 ثابت", "sd:f"),
        ],
        [("↩️ تنظیمات", "ast")],
    ]


def tokens_text(items: List[dict], count: int) -> str:
    if count == 0:
        return rtl([
            b("🎫 توکن‌ها"),
            "",
            "هنوز توکنی ثبت نشده.",
            "با دکمه‌ی «➕ افزودن توکن» اضافه کن.",
        ])
    lines = [b(f"🎫 توکن‌ها ({count})"), ""]
    for item in items:
        lines.append(f"{item['id']}. {esc(item['mask'])}  ({esc(item['quota'])})")
    lines.append("")
    lines.append("سهمیه‌ی هر توکن در پرانتز است.")
    return rtl(lines)


def tokens_rows(items: List[dict], count: int) -> Rows:
    delete_row = [(f"🗑 {item['id']}", f"tk:d:{item['id'] - 1}") for item in items]
    rows = [delete_row[i:i + 5] for i in range(0, len(delete_row), 5)]
    rows.append([("➕ افزودن توکن", "tk:a"), ("↩️ پنل مدیریت", "ap")])
    return rows


def templates_text(templates: List[dict]) -> str:
    if not templates:
        return rtl([
            b("📋 تمپلیت‌ها"),
            "",
            "هنوز تمپلیتی ثبت نشده.",
            "با دکمه‌ی «➕ افزودن تمپلیت» اضافه کن.",
        ])
    lines = [b(f"📋 تمپلیت‌ها ({len(templates)})"), ""]
    for t in templates:
        prompt = t["prompt"] if len(t["prompt"]) <= 70 else t["prompt"][:69] + "…"
        lines.append(f"{t['id']}. {esc(t['title'])}")
        lines.append(f"    {esc(prompt)}")
    return rtl(lines)


def templates_rows(templates: List[dict]) -> Rows:
    delete_row = [(f"🗑 {t['id']}", f"tl:d:{t['id']}") for t in templates]
    rows = [delete_row[i:i + 5] for i in range(0, len(delete_row), 5)]
    rows.append([("➕ افزودن تمپلیت", "tl:a"), ("↩️ پنل مدیریت", "ap")])
    return rows


def status_text(
    count_tokens: int,
    count_templates: int,
    stored_settings: Optional[dict],
    reserve_seconds: int,
    space_base: str,
) -> str:
    st = S.normalize(stored_settings)
    return rtl([
        b("📊 وضعیت ربات"),
        "",
        "🤖 ربات: فعال ✅",
        f"🎫 توکن‌ها: {count_tokens}    📋 تمپلیت‌ها: {count_templates}",
        f"🖼 نسبت تصویر: {size_label(st['size'])}",
        f"🔧 step: {steps_label(st['steps'])}",
        f"🎚 CFG: {cfg_label(st['cfg'])}",
        f"⏱ رزرو هر ساخت: {reserve_seconds} ثانیه",
        f"🌐 Space مدل: {esc(space_base)}",
    ])


def status_rows() -> Rows:
    return [
        [("🔄 به‌روزرسانی", "as"), ("↩️ پنل مدیریت", "ap")],
    ]


# ——————————————— متن‌های ورودی ادمین ———————————————
ASK_ADMIN_TOKENS = rtl([
    b("🎫 افزودن توکن"),
    "",
    "توکن‌ها را هر کدام در یک خط بفرست (با hf_ شروع می‌شوند):",
])

ASK_ADMIN_TEMPLATE = rtl([
    b("📋 افزودن تمپلیت"),
    "",
    "به این شکل بفرست:",
    "عنوان | پرامپت",
    "",
    "مثال:",
    "عکس انیمه | anime style portrait, soft light, detailed",
])

ASK_ADMIN_NEGATIVE = rtl([
    b("🚫 پرامپت منفی"),
    "",
    "متن پرامپت منفی را بفرست (فقط در حالت «کیفیت بالا» اثر دارد).",
    "برای برگشت به پیش‌فرض بنویس: پیش‌فرض",
])

ASK_ADMIN_SEED = rtl([
    b("🔢 seed ثابت"),
    "",
    "یک عدد بفرست (۰ تا 2147483647).",
    "برای تصادفی شدن دوباره بنویس: تصادفی",
])

ASK_ADMIN_STEPS = rtl([
    b("🔧 تعداد Step"),
    "",
    "یک عدد بین ۱ تا ۵۰ بفرست (مثال: 12).",
    "برای پیش‌فرض بنویس: پیش‌فرض",
])

ASK_ADMIN_CFG = rtl([
    b("🎚 CFG"),
    "",
    "یک عدد بین ۱ تا ۱۰ بفرست (مثال: 4.5).",
    "برای پیش‌فرض بنویس: پیش‌فرض",
])

ADMIN_CANCEL_HINT = rtl(["برای لغو، دکمه‌ی «❌ لغو» یا هر دستور دیگری را بزن."])
ADMIN_INPUT_CANCELLED = rtl(["لغو شد."])
ADMIN_SET_DONE = rtl(["ذخیره شد ✅"])

ADMIN_OFF = rtl(["این قابلیت فعال نیست."])
ADMIN_NEED_SECRET = rtl(["برای ورود مدیر: /admin &lt;رمز&gt;"])
ADMIN_BAD_SECRET = rtl(["رمز نادرست است."])

TOKEN_ADDED = rtl([b("✅ توکن افزوده شد.")])
TOKEN_DUPLICATE = rtl(["این توکن قبلاً ثبت شده است."])
TOKEN_BAD_PREFIX = rtl(["توکن باید با hf_ شروع شود."])
TOKEN_DELETED = rtl([b("🗑 توکن حذف شد.")])
TOKEN_BAD = rtl(["شماره‌ی توکن نامعتبر است. با /tokens فهرست را ببین."])

TEMPLATE_ADD_FORMAT = rtl(["قالب درست:", "/template_add عنوان | پرامپت"])
TEMPLATE_DELETED = rtl([b("🗑 تمپلیت حذف شد.")])
TEMPLATE_BAD = rtl(["شماره‌ی تمپلیت نامعتبر است. با /templates فهرست را ببین."])

SET_FORMAT = rtl(["قالب درست:", "/set &lt;کلید&gt; &lt;مقدار&gt;", "مثال: /set size 2:3"])
SETTINGS_RESET = rtl([b("♻️ تنظیمات به پیش‌فرض برگشت.")])

STORE_ERROR_TITLE = b("خطای ذخیره‌سازی")


def admin_cancel_rows() -> Rows:
    return [[("❌ لغو", "xx")]]
