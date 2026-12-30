"""
settings.py — تنظیمات ساخت تصویر که ادمین از داخل ربات عوض می‌کند

کلیدها (همه اختیاری؛ مقدار «پیش‌فرض» یعنی همان رفتار قبلی):
  • size      : auto | 1:1 | 2:3 | 3:2 | 9:16 | 16:9
                «auto» یعنی نزدیک‌ترین نسبت به خود عکس ورودی انتخاب شود.
  • steps     : default | عدد ۱ تا ۵۰  (default = پیش‌فرض حالت: سریع ۸ / کیفیت ۳۵)
  • cfg       : default | عدد ۱ تا ۱۰   (default = پیش‌فرض حالت: سریع ۱ / کیفیت ۵)
  • negative  : default | متن دلخواه
  • seed      : random | عدد صحیح (random = هر بار یک seed تازه)

تنظیمات در همان فایل رمزنگاری‌شده‌ی Dataset ذخیره می‌شود (بخش settings).
"""

import math
import random
from typing import Optional, Tuple

import omni_bot.config as cfg

# برچسب‌هایی که دراپ‌داون «Output size» در Space مدل دارد (باید دقیقاً یکی باشد)
SIZE_PRESETS = {
    "1:1": "Square 1:1 (1024x1024)",
    "2:3": "Portrait 2:3 (768x1152)",
    "3:2": "Landscape 3:2 (1152x768)",
    "9:16": "Portrait 9:16 (768x1344)",
    "16:9": "Landscape 16:9 (1344x768)",
}

SIZE_RATIOS = {
    "1:1": 1.0,
    "2:3": 2 / 3,
    "3:2": 3 / 2,
    "9:16": 9 / 16,
    "16:9": 16 / 9,
}

DEFAULT_SETTINGS = {
    "size": "auto",
    "steps": "default",
    "cfg": "default",
    "negative": "default",
    "seed": "random",
}

SETTING_KEYS = tuple(DEFAULT_SETTINGS.keys())

# نام‌های جایگزین که ادمین ممکن است تایپ کند
KEY_ALIASES = {
    "ratio": "size",
    "aspect": "size",
    "aspect_ratio": "size",
    "true_cfg": "cfg",
    "true_cfg_scale": "cfg",
    "scale": "cfg",
    "negative_prompt": "negative",
    "neg": "negative",
    "step": "steps",
}

MAX_STEPS = 50
MIN_CFG = 1.0
MAX_CFG = 10.0
MAX_SEED = 2**31 - 1

# پیش‌فرض هر حالت در Space مدل (اگر ادمین مقدار «default» بگذارد همین‌ها می‌روند)
# این‌ها را باید همیشه صریح فرستاد؛ چون در تابع /generate مقدار پیش‌فرض پارامتر
# steps=۸ و true_cfg_scale=۱ است و در حالت Quality با حذف آن‌ها نتیجه خراب می‌شود.
MODE_DEFAULTS = {
    "turbo": {"steps": 8, "true_cfg_scale": 1.0},
    "quality": {"steps": 35, "true_cfg_scale": 5.0},
}

SIZE_CHOICES = ["auto", *SIZE_PRESETS.keys()]


def normalize(raw: Optional[dict]) -> dict:
    """ادغام مقادیر ذخیره‌شده با پیش‌فرض‌ها؛ مقدار نامعتبر نادیده گرفته می‌شود."""
    out = dict(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return out
    for key in SETTING_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if key == "negative":
            if isinstance(value, str) and value != "":
                out[key] = value
            continue
        ok, normalized = parse_setting(key, str(value))
        if ok:
            out[key] = normalized
    return out


def parse_setting(key: str, value: str) -> Tuple[bool, str]:
    """اعتبارسنجی یک مقدار. خروجی: (درست بود؟، مقدارِ نرمال‌شده یا متن خطا)."""
    k = (key or "").strip().lower()
    k = KEY_ALIASES.get(k, k)
    v = (value or "").strip()
    if k not in SETTING_KEYS:
        return False, "کلید ناشناخته است. کلیدها: size, steps, cfg, negative, seed"
    if k == "size":
        v = v.lower().replace(" ", "")
        if v.startswith("ratio:"):
            v = v[len("ratio:"):]
        if v == "default":
            v = "auto"
        if v in SIZE_CHOICES:
            return True, v
        return False, "نسبت تصویر باید یکی از این‌ها باشد: auto, 1:1, 2:3, 3:2, 9:16, 16:9"
    if k == "steps":
        if v.lower() in ("default", "auto", "-", "پیش‌فرض"):
            return True, "default"
        try:
            n = int(v.replace("٫", "").strip())
        except ValueError:
            return False, "تعداد step باید عدد ۱ تا ۵۰ باشد یا default."
        if not (1 <= n <= MAX_STEPS):
            return False, f"تعداد step باید بین ۱ و {MAX_STEPS} باشد."
        return True, str(n)
    if k == "cfg":
        if v.lower() in ("default", "auto", "-", "پیش‌فرض"):
            return True, "default"
        try:
            x = float(v)
        except ValueError:
            return False, f"CFG باید عدد بین {MIN_CFG} و {MAX_CFG} باشد یا default."
        if not (MIN_CFG <= x <= MAX_CFG):
            return False, f"CFG باید بین {MIN_CFG} و {MAX_CFG} باشد."
        return True, str(x)
    if k == "negative":
        if v.lower() in ("default", "-", "پیش‌فرض", "off", "خاموش"):
            return True, "default"
        if len(v) > 1000:
            return False, "پرامپت منفی طولانی‌تر از ۱۰۰۰ نویسه است."
        return True, v
    if k == "seed":
        if v.lower() in ("random", "auto", "default", "تصادفی"):
            return True, "random"
        try:
            n = int(v)
        except ValueError:
            return False, f"seed باید عدد صحیح (۰ تا {MAX_SEED}) یا random باشد."
        if not (0 <= n <= MAX_SEED):
            return False, f"seed باید بین ۰ و {MAX_SEED} باشد."
        return True, str(n)
    return False, "کلید ناشناخته است."


def canonical_key(key: str) -> Optional[str]:
    k = (key or "").strip().lower()
    k = KEY_ALIASES.get(k, k)
    return k if k in SETTING_KEYS else None


def image_aspect_ratio(image_path: Optional[str]) -> Optional[float]:
    """نسبت عرض به ارتفاع عکس ورودی؛ اگر خواندنش ممکن نبود None."""
    if not image_path:
        return None
    try:
        from PIL import Image

        with Image.open(image_path) as im:
            w, h = im.size
        if w and h:
            return w / h
    except Exception:
        return None
    return None


def pick_closest_size(aspect_ratio: Optional[float]) -> str:
    """برچسب نزدیک‌ترین اندازه‌ی موجود در Space به این نسبت تصویر.

    از فاصله‌ی لگاریتمی نسبت‌ها استفاده می‌شود تا ۲:۳ و ۳:۲ به یک اندازه
    «نزدیک» شمرده شوند. اگر نسبت داده نشود، مربع برمی‌گردد.
    """
    if not aspect_ratio or aspect_ratio <= 0:
        return SIZE_PRESETS["1:1"]
    target = math.log(aspect_ratio)
    best_key = min(
        SIZE_PRESETS,
        key=lambda k: abs(target - math.log(SIZE_RATIOS[k])),
    )
    return SIZE_PRESETS[best_key]


def resolve_size(size_setting: str, input_path: Optional[str]) -> str:
    """مقدار تنظیم size را به برچسب واقعی دراپ‌داون Space تبدیل می‌کند."""
    key = (size_setting or "auto").strip().lower()
    if key in SIZE_PRESETS:
        return SIZE_PRESETS[key]
    if key == "auto":
        aspect = image_aspect_ratio(input_path)
        if aspect is None:
            # عکس ورودی نیست یا خوانده نشد: به اندازه‌ی پیش‌فرض تنظیمات برگرد
            return cfg.OMNI_SIZE
        return pick_closest_size(aspect)
    return cfg.OMNI_SIZE


def resolve_negative(negative_setting: str) -> str:
    """مقدار تنظیم negative را به متن ارسالی به Space تبدیل می‌کند."""
    if not negative_setting or negative_setting == "default":
        return cfg.OMNI_NEGATIVE_PROMPT
    return negative_setting


def resolve_seed(seed_setting: str) -> int:
    """seed: «random» یعنی هر بار یک عدد تازه؛ وگرنه همان عدد ثابت."""
    if not seed_setting or seed_setting == "random":
        return random.randint(0, MAX_SEED)
    return int(seed_setting)


def resolve(stored: Optional[dict], input_path: Optional[str], mode: str = "turbo") -> dict:
    """تنظیمات ذخیره‌شده ← پارامترهای واقعی برای build_payload.

    کلیدها: size (برچسب)، negative_prompt، steps، true_cfg_scale، seed.
    steps و true_cfg_scale همیشه صریح فرستاده می‌شوند تا در حالت کیفیت، پیش‌فرض
    اشتباهِ تابع Space (۸ step) جای مقدار درست (۳۵ step) را نگیرد.
    """
    s = normalize(stored)
    defaults = MODE_DEFAULTS.get("quality" if mode == "quality" else "turbo")
    steps = defaults["steps"] if s["steps"] == "default" else int(s["steps"])
    cfg_scale = defaults["true_cfg_scale"] if s["cfg"] == "default" else float(s["cfg"])
    return {
        "size": resolve_size(s["size"], input_path),
        "negative_prompt": resolve_negative(s["negative"]),
        "steps": steps,
        "true_cfg_scale": cfg_scale,
        "seed": resolve_seed(s["seed"]),
    }


# ——————————————— پله‌های دکمه‌های ± در پنل مدیریت ———————————————
STEP_CHOICES = (2, 4, 6, 8, 12, 16, 20, 25, 30, 35, 40, 50)
CFG_MIN = 1.0
CFG_MAX = 10.0
CFG_STEP = 0.5


def next_steps(value: str, delta: int) -> str:
    """مقدار بعدی steps با ± یک پله. «default» از ۸ (پیش‌فرض حالت سریع) شروع می‌شود."""
    base = 8 if value in ("default", None, "") else int(value)
    if delta > 0:
        for choice in STEP_CHOICES:
            if choice > base:
                return str(choice)
        return str(STEP_CHOICES[-1])
    for choice in reversed(STEP_CHOICES):
        if choice < base:
            return str(choice)
    return str(STEP_CHOICES[0])


def next_cfg(value: str, delta: int) -> str:
    """مقدار بعدی CFG با ± ۰.۵. «default» از ۱.۰ (پیش‌فرض حالت سریع) شروع می‌شود."""
    base = CFG_MIN if value in ("default", None, "") else float(value)
    x = round((base + CFG_STEP * delta) * 2) / 2
    x = max(CFG_MIN, min(CFG_MAX, x))
    return str(x)
