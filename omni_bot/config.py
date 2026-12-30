"""
config.py — خواندن تنظیمات ربات Omni از متغیرهای محیطی (Space Secrets / .env).

این ماژول مستقل است و با ربات آپ‌اسکیل (پوشه‌ی bot/) تداخلی ندارد؛
هر ربات توکن تلگرام، Space و Dataset جدا دارد.
"""

import os


def env(name: str, default=None):
    """خواندن یک متغیر محیطی (مقدار پیش‌فرض در صورت نبودن)."""
    return os.environ.get(name, default)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# ——— تنظیمات اصلی ———
BOT_TOKEN = env("BOT_TOKEN")                        # توکن ربات جدید از @BotFather
ADMIN_SECRET = env("ADMIN_SECRET")                  # رمز ورود مدیر (دستور /admin)
TOKEN_ENCRYPTION_KEY = env("TOKEN_ENCRYPTION_KEY")  # کلید مستر رمزنگاری توکن‌ها و تمپلیت‌ها

# ——— ذخیره‌گاه پایدار (Dataset خصوصی HF) ———
STORE_HF_TOKEN = env("STORE_HF_TOKEN")              # توکن با دسترسی write به Dataset
STORE_DATASET = env("STORE_DATASET")                # مثال: "Arsalan8787/PhotoEdit"

# ——— Space مدل Qwen-Image 2.1 Uncensored Omni ———
OMNI_SPACE_BASE = env(
    "OMNI_SPACE_BASE", "https://jamaltan32-qwen-image-21-uncensored-omni.hf.space"
).rstrip("/")
# نام endpoint در Gradio (از صفحه‌ی «Use via API» همان Space یا {OMNI_SPACE_BASE}/gradio_api/info)
OMNI_API_NAME = env("OMNI_API_NAME", "/generate")
# برچسب‌هایی که دراپ‌داون Mode در Space دارد (باید دقیقاً با Space یکی باشد)
OMNI_MODE_TURBO = env("OMNI_MODE_TURBO", "Turbo - 8 steps (fast)")
OMNI_MODE_QUALITY = env("OMNI_MODE_QUALITY", "Quality - 35 steps (slower)")
# اندازه‌ی خروجی (دراپ‌داون Output size در Space)
OMNI_SIZE = env("OMNI_SIZE", "Square 1:1 (1024x1024)")
# پرامپت منفی؛ یک فاصله (" ") یعنی true-CFG روشن بماند (در حالت Turbo بی‌اثر است)
OMNI_NEGATIVE_PROMPT = env("OMNI_NEGATIVE_PROMPT", " ")
# سهمیه‌ای که برای یک تولید رزرو می‌شود (ثانیه). مقدار واقعی را از لاگ اولین اجرا بگیرید.
OMNI_RESERVE_SECONDS = env_int("OMNI_RESERVE_SECONDS", 120)

# ——— عمومی ———
MAX_CONCURRENT_JOBS = env_int("MAX_CONCURRENT_JOBS", 1)
PORT = env_int("PORT", 7860)
