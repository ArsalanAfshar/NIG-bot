"""
bot.py — ربات تلگرام Omni (aiogram 3، long-polling) با دکمه‌های شیشه‌ای

جریان کاربر (بدون دستور):
  1) عکس را می‌فرستد (عکس یا فایل تصویری).
  2) دکمه‌های تمپلیت‌ها را می‌بیند؛ یکی را می‌زند و همان لحظه با حالت سریع ساخته می‌شود،
     یا «✍️ پرامپت دلخواه» را می‌زند، پرامپت را می‌نویسد و بعد حالت (سریع / کیفیت) را می‌زند.
  3) خروجی به‌صورت فایل JPG ارسال می‌شود.

جریان مدیر (فقط پس از /admin <رمز>):
  • `/admin` پنل مدیریت با دکمه‌های شیشه‌ای را باز می‌کند (تنظیمات، وضعیت، توکن‌ها، تمپلیت‌ها).
  • همه‌ی کارها با دکمه قابل انجام است؛ دستورهای متنی قبلی هم کار می‌کنند.

دو نکته‌ی مهم:
  • هر خواندن/نوشتن فایل ذخیره (Dataset) در نخ جدا (asyncio.to_thread) انجام می‌شود تا
    حلقه‌ی asyncio ربات — و در نتیجه long-polling تلگرام — قفل نشود.
  • تغییرها بی‌درنگ در همان فایل ذخیره می‌شوند و تغییر برگشتی (rollback) دارند؛ پس توکن یا
    تمپلیت تازه همان لحظه فعال است و به «به‌روزرسانی وضعیت» Space نیازی نیست.
"""

import asyncio
import logging
import os
import tempfile
import time
from typing import Dict, List, Optional, Tuple

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

import omni_bot.client as client
import omni_bot.commands as C
import omni_bot.config as cfg
import omni_bot.settings as S
from omni_bot.router import NoQuotaError, choose_token
from omni_bot.store import StoreError, TokenStore, mask

log = logging.getLogger("omni_bot")

_store: Optional[TokenStore] = None
# وضعیت گفت‌وگو در حافظه (برای هر کاربر)
pending_image: Dict[int, str] = {}                 # عکس دریافت‌شده، منتظر انتخاب تمپلیت/پرامپت
awaiting_prompt: Dict[int, str] = {}               # عکس، منتظر پرامپت متنی
awaiting_mode: Dict[int, Tuple[str, str]] = {}     # (مسیر عکس، پرامپت) منتظر انتخاب سرعت
# ورودی در انتظار مدیر: uid → (نوع، پیامِ پرسش، زمان پرسش)
admin_input: Dict[int, Tuple[str, Message, float]] = {}

JOB_SEM: Optional[asyncio.Semaphore] = None
POLLING_STARTED = False   # app.py از این برای نمایش «فعال» در صفحه‌ی وضعیت استفاده می‌کند

INPUT_TOKENS = "tokens"
INPUT_TEMPLATE = "template"
INPUT_NEGATIVE = "negative"
INPUT_SEED = "seed"
INPUT_STEPS = "steps"
INPUT_CFG = "cfg"
INPUT_TTL_S = 900          # پرسش بی‌جواب بعد از ۱۵ دقیقه بی‌اثر می‌شود
TYPING_MAX_S = 300         # «در حال تایپ…» بیشتر از ۵ دقیقه فرستاده نمی‌شود


# ——————————————————— ابزارهای پایه ———————————————————
def get_store() -> TokenStore:
    """ذخیره‌سازی ساخته‌شده. اگر هنوز بارگذاری نشده باشد StoreError می‌دهد."""
    if _store is None:
        raise StoreError("ذخیره‌سازی هنوز بارگذاری نشده است.")
    return _store


def set_store(store: Optional[TokenStore]):
    """برای تست‌ها: جایگزینی ذخیره‌سازی."""
    global _store
    _store = store


async def ensure_store() -> TokenStore:
    """ساخت ذخیره‌سازی در نخ جدا (بارگذاری از Dataset ممکن است چند ثانیه طول بکشد)."""
    global _store
    if _store is None:
        _store = await asyncio.to_thread(TokenStore)
    return _store


async def _db(fn, *args):
    """اجرای یک عملیات ذخیره‌سازی (خواندن یا نوشتن) در نخ جدا."""
    return await asyncio.to_thread(fn, get_store(), *args)


async def is_admin(user_id: int) -> bool:
    if not cfg.ADMIN_SECRET:
        return False  # بدون رمز، هیچ‌کس مدیر نیست
    try:
        return bool(await _db(TokenStore.is_admin_id, user_id))
    except StoreError:
        return False


def kb(rows: List[List[Tuple[str, str]]]) -> Optional[InlineKeyboardMarkup]:
    """تبدیل ردیف‌های (برچسب، callback_data) به کیبورد شیشه‌ای تلگرام."""
    keyboard = [
        [InlineKeyboardButton(text=label, callback_data=data) for label, data in row]
        for row in rows
        if row
    ]
    keyboard = [row for row in keyboard if row]
    return InlineKeyboardMarkup(inline_keyboard=keyboard) if keyboard else None


def _store_error_text(e: Exception) -> str:
    return C.rtl([C.b("خطای ذخیره‌سازی"), C.esc(str(e))])


def _to_jpg(path: str) -> str:
    from PIL import Image

    out = os.path.splitext(path)[0] + ".result.jpg"
    with Image.open(path) as im:
        im.convert("RGB").save(out, "JPEG", quality=95)
    return out


def _mode_label(mode: str) -> str:
    return cfg.OMNI_MODE_QUALITY if mode == "quality" else cfg.OMNI_MODE_TURBO


def _remove(path: Optional[str]):
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def _forget_pending(uid: int):
    """پاک کردن وضعیت گفت‌وگوی کاربر (فایل‌های موقت هم حذف می‌شوند).
    پرسشِ بی‌جوابِ مدیر را عمداً دست نمی‌زنیم؛ آن با _cancel_admin_input لغو می‌شود."""
    for d in (pending_image, awaiting_prompt):
        _remove(d.pop(uid, None))
    awaiting_mode.pop(uid, None)


# ——————————————————— نمایش پیام ———————————————————
async def _show(
    message: Message,
    view: Tuple[str, Optional[InlineKeyboardMarkup]],
    edit: bool = True,
):
    """صفحه‌ای را نشان می‌دهد. edit=True یعنی پیام از خود ربات است و ویرایش می‌شود؛
    edit=False یعنی پیام کاربر است و باید پیام تازه فرستاده شود."""
    text, markup = view
    if edit:
        try:
            await message.edit_text(text, reply_markup=markup)
            return
        except Exception:
            pass
    try:
        await message.answer(text, reply_markup=markup)
    except Exception:
        log.exception("could not show message")


async def _show_text(message: Message, text: str, edit: bool = True):
    await _show(message, (text, None), edit=edit)


async def _typing_loop(bot: Bot, chat_id: int, stop: asyncio.Event):
    """نشانگر «در حال ارسال عکس…» تا وقتی تولید تمام شود."""
    started = time.monotonic()
    while not stop.is_set() and time.monotonic() - started < TYPING_MAX_S:
        try:
            await bot.send_chat_action(chat_id, ChatAction.UPLOAD_PHOTO)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=4)
        except asyncio.TimeoutError:
            pass


# ——————————————————— ساخت تصویر ———————————————————
async def run_job(bot: Bot, status: Message, user_id: int, input_path: str, prompt: str, mode: str):
    """تولید یک تصویر با مسیریاب توکن. پیامِ وضعیت همان پیامِ دکمه‌دار قبلی است."""
    global JOB_SEM
    if JOB_SEM is None:
        JOB_SEM = asyncio.Semaphore(max(1, cfg.MAX_CONCURRENT_JOBS))
    try:
        await status.edit_text(C.STATUS_GENERATING, reply_markup=None)
    except Exception:
        status = await status.answer(C.STATUS_GENERATING)
    chat_id = status.chat.id
    stop = asyncio.Event()
    typing = asyncio.create_task(_typing_loop(bot, chat_id, stop))

    out_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    out_tmp.close()
    result_path = None
    try:
        async with JOB_SEM:
            store = get_store()
            tokens = await asyncio.to_thread(store.plain_tokens)
            if not tokens:
                raise NoQuotaError("هیچ توکنی ثبت نشده است.")
            exclude: set = set()
            while True:
                idx, token, _remaining = await choose_token(
                    tokens, cfg.OMNI_RESERVE_SECONDS, exclude
                )
                params = S.resolve(store.settings(), input_path, mode)
                try:
                    await asyncio.to_thread(
                        client.generate, token, prompt, _mode_label(mode),
                        input_path, out_tmp.name, params,
                    )
                    break
                except client.QuotaExceededError as e:
                    exclude.add(idx)
                    log.info("quota exhausted on account #%s (%s)", idx + 1, e)
            result_path = await asyncio.to_thread(_to_jpg, out_tmp.name)

        try:
            await status.edit_text(C.RESULT_CAPTION)
        except Exception:
            pass
        await status.answer_document(FSInputFile(result_path, filename="result.jpg"))
    except NoQuotaError as e:
        log.warning("no quota: %s", e)
        text = C.ERR_NO_QUOTA
        if await is_admin(user_id):
            text = C.rtl([C.b("⏳ سهمیه‌ی امروز تمام شد."), C.esc(str(e))])
        await _show_text(status, text)
    except client.QuotaExceededError as e:
        log.warning("quota exhausted on all tokens: %s", e)
        await _show_text(status, C.ERR_NO_QUOTA)
    except Exception as e:  # خطای عمومی: پیام کوتاه برای کاربر، جزئیات برای مدیر و لاگ
        log.error("generation failed: %s: %s", type(e).__name__, e)
        text = C.ERR_GENERIC
        if await is_admin(user_id):
            text = C.rtl([
                "😔 ساخت تصویر انجام نشد.",
                f"{C.esc(type(e).__name__)}: {C.esc(str(e)[:300])}",
            ])
        await _show_text(status, text)
    finally:
        stop.set()
        try:
            await typing
        except Exception:
            pass
        _remove(input_path)
        _remove(out_tmp.name)
        _remove(result_path)


# ——————————————————— صفحه‌های پنل مدیر ———————————————————
async def _panel_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    store = get_store()
    count = await asyncio.to_thread(store.count)
    templates = await asyncio.to_thread(store.templates)
    settings = await asyncio.to_thread(store.settings)
    return C.panel_text(count, len(templates), settings), kb(C.panel_rows())


async def _settings_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.settings_text(settings), kb(C.settings_rows(settings))


async def _size_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.size_text(settings), kb(C.size_rows(settings))


async def _steps_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.steps_text(settings), kb(C.steps_rows(settings))


async def _cfg_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.cfg_text(settings), kb(C.cfg_rows(settings))


async def _negative_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.negative_text(settings), kb(C.negative_rows(settings))


async def _seed_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    settings = await asyncio.to_thread(get_store().settings)
    return C.seed_text(settings), kb(C.seed_rows(settings))


async def _status_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    store = get_store()
    count = await asyncio.to_thread(store.count)
    templates = await asyncio.to_thread(store.templates)
    settings = await asyncio.to_thread(store.settings)
    text = C.status_text(
        count, len(templates), settings, cfg.OMNI_RESERVE_SECONDS, cfg.OMNI_SPACE_BASE,
    )
    return text, kb(C.status_rows())


async def _templates_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    templates = await asyncio.to_thread(get_store().templates)
    return C.templates_text(templates), kb(C.templates_rows(templates))


async def _tokens_items() -> List[dict]:
    tokens = await asyncio.to_thread(get_store().plain_tokens)

    async def quota_text(token: str) -> str:
        try:
            info = await asyncio.to_thread(client.quota, token)
            return f"{client.remaining_seconds(info)}s"
        except Exception:
            return "?"

    quotas = await asyncio.gather(*[quota_text(t) for t in tokens])
    return [
        {"id": i, "mask": mask(t), "quota": q}
        for i, (t, q) in enumerate(zip(tokens, quotas), start=1)
    ]


async def _tokens_view() -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    count = await asyncio.to_thread(get_store().count)
    items = await _tokens_items() if count else []
    return C.tokens_text(items, count), kb(C.tokens_rows(items, count))


async def _show_panel(message: Message, edit: bool = True):
    """پنل مدیریت را نشان می‌دهد و ذخیره‌سازی را تازه می‌کند تا تغییرهایی که
    بیرون از ربات در Dataset انجام شده هم همین لحظه دیده شوند."""
    try:
        await asyncio.to_thread(get_store().reload)
    except StoreError as e:
        log.warning("store reload failed: %s", e)
    except Exception as e:  # noqa: BLE001 - نباید باز شدن پنل را بشکند
        log.warning("store reload error: %s", type(e).__name__)
    await _show(message, await _panel_view(), edit=edit)


# ——————————————————— ورودی‌های متنی مدیر ———————————————————
async def _ask_admin_input(message: Message, uid: int, kind: str, ask_text: str):
    ask = await message.answer(ask_text, reply_markup=kb(C.admin_cancel_rows()))
    admin_input[uid] = (kind, ask, time.monotonic())


async def _cancel_admin_input(uid: int) -> bool:
    """اگر مدیر منتظر ورودی متنی است، آن را لغو و پیامش را به «لغو شد» تبدیل می‌کند."""
    item = admin_input.pop(uid, None)
    if not item:
        return False
    await _show_text(item[1], C.ADMIN_INPUT_CANCELLED)
    return True


async def _handle_admin_text(m: Message, uid: int, kind: str, text: str, ask: Message):
    store = get_store()
    if kind == INPUT_TOKENS:
        lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        valid = [t for t in lines if t.startswith("hf_")]
        invalid = len(lines) - len(valid)
        added, dup = await asyncio.to_thread(store.add_many, valid)
        admin_input.pop(uid, None)
        await _show_text(ask, C.rtl([
            C.b("🎫 نتیجه‌ی افزودن توکن"),
            f"✅ افزوده شد: {added}",
            f"🔁 تکراری: {dup}",
            f"⚠️ نامعتبر (بدون hf_): {invalid}",
        ]))
        return
    if kind == INPUT_TEMPLATE:
        parsed = C.parse_template_args(text)
        if not parsed:
            await m.answer(C.TEMPLATE_ADD_FORMAT)
            return
        title, prompt = parsed
        new_id = await asyncio.to_thread(store.add_template, title, prompt)
        admin_input.pop(uid, None)
        await _show(ask, await _templates_view())
        await m.answer(C.rtl([C.b(f"✅ تمپلیت {new_id} ثبت شد.")]))
        return
    # ورودی‌های عددی/متنی تنظیمات: مقدار ذخیره و همان صفحه‌ی بخش باز می‌شود
    if kind in (INPUT_STEPS, INPUT_CFG, INPUT_NEGATIVE, INPUT_SEED):
        ok, value = S.parse_setting(kind, text)
        if not ok:
            # خطا را با همان پرسش نشان می‌دهیم تا کاربر بداند چه بخواهد
            await m.answer(C.rtl([C.esc(value)]))
            return
        await asyncio.to_thread(store.set_setting, kind, value)
        admin_input.pop(uid, None)
        view = {
            INPUT_STEPS: _steps_view,
            INPUT_CFG: _cfg_view,
            INPUT_NEGATIVE: _negative_view,
            INPUT_SEED: _seed_view,
        }[kind]
        await _show(ask, await view())
        return


# ——————————————————— دکمه‌های شیشه‌ای ———————————————————
async def _safe_cb(q: CallbackQuery, text: str = ""):
    try:
        await q.answer(text)
    except Exception:
        pass


async def _on_template_choice(bot: Bot, q: CallbackQuery, uid: int):
    path = pending_image.pop(uid, None)
    await _safe_cb(q)
    if not path:
        await q.message.answer(C.NEED_IMAGE)
        return
    template_id = int((q.data or "tpl:0").split(":", 1)[1])
    tpl = await asyncio.to_thread(get_store().get_template, template_id)
    if not tpl:
        _remove(path)
        await q.message.answer(C.STALE_TEMPLATE)
        return
    await run_job(bot, q.message, uid, path, tpl["prompt"], "turbo")


async def _on_custom(q: CallbackQuery, uid: int):
    path = pending_image.pop(uid, None)
    await _safe_cb(q)
    if not path:
        await q.message.answer(C.NEED_IMAGE)
        return
    awaiting_prompt[uid] = path
    await _show_text(q.message, C.ASK_PROMPT)


async def _on_mode(bot: Bot, q: CallbackQuery, uid: int):
    item = awaiting_mode.pop(uid, None)
    await _safe_cb(q)
    if not item:
        await q.message.answer(C.NEED_IMAGE_AGAIN)
        return
    path, prompt = item
    mode = "quality" if (q.data or "").endswith("quality") else "turbo"
    await run_job(bot, q.message, uid, path, prompt, mode)


ADMIN_CALLBACK_PREFIXES = (
    "ap", "ast", "as", "tk", "tl", "sz", "st", "cf", "ng", "sd", "sr", "xx",
)


def is_admin_callback(data: str) -> bool:
    return (data or "").startswith(ADMIN_CALLBACK_PREFIXES)


async def _on_admin_callback(q: CallbackQuery, uid: int) -> bool:
    """دکمه‌های پنل مدیر. خروجی: True اگر این دکمه مدیریتی بود."""
    data = q.data or ""
    if not is_admin_callback(data):
        return False
    await _safe_cb(q)
    if not await is_admin(uid):
        await q.message.answer(C.USER_HELP)
        return True
    store = get_store()
    msg = q.message
    if data != "xx":
        await _cancel_admin_input(uid)
    try:
        if data == "ap":
            await _show_panel(msg)
        elif data == "ast":
            await _show(msg, await _settings_view())
        # ——— نسبت تصویر ———
        elif data == "sz":
            await _show(msg, await _size_view())
        elif data.startswith("sz:c:"):
            ok, value = S.parse_setting("size", data.split(":", 2)[2])
            if ok:
                await asyncio.to_thread(store.set_setting, "size", value)
            await _show(msg, await _size_view())
        # ——— تعداد Step ———
        elif data == "st":
            await _show(msg, await _steps_view())
        elif data == "st:e":
            await _ask_admin_input(msg, uid, INPUT_STEPS, C.ASK_ADMIN_STEPS)
        elif data.startswith("st:s:"):
            ok, value = S.parse_setting("steps", data.split(":", 2)[2])
            if ok:
                await asyncio.to_thread(store.set_setting, "steps", value)
            await _show(msg, await _steps_view())
        elif data in ("st:+", "st:-"):
            current = S.normalize(await asyncio.to_thread(store.settings))["steps"]
            value = S.next_steps(current, 1 if data.endswith("+") else -1)
            await asyncio.to_thread(store.set_setting, "steps", value)
            await _show(msg, await _steps_view())
        elif data == "st:d":
            await asyncio.to_thread(store.clear_setting, "steps")
            await _show(msg, await _steps_view())
        # ——— CFG ———
        elif data == "cf":
            await _show(msg, await _cfg_view())
        elif data == "cf:e":
            await _ask_admin_input(msg, uid, INPUT_CFG, C.ASK_ADMIN_CFG)
        elif data.startswith("cf:s:"):
            ok, value = S.parse_setting("cfg", data.split(":", 2)[2])
            if ok:
                await asyncio.to_thread(store.set_setting, "cfg", value)
            await _show(msg, await _cfg_view())
        elif data in ("cf:+", "cf:-"):
            current = S.normalize(await asyncio.to_thread(store.settings))["cfg"]
            value = S.next_cfg(current, 1 if data.endswith("+") else -1)
            await asyncio.to_thread(store.set_setting, "cfg", value)
            await _show(msg, await _cfg_view())
        elif data == "cf:d":
            await asyncio.to_thread(store.clear_setting, "cfg")
            await _show(msg, await _cfg_view())
        # ——— پرامپت منفی ———
        elif data == "ng":
            await _show(msg, await _negative_view())
        elif data == "ng:e":
            await _ask_admin_input(msg, uid, INPUT_NEGATIVE, C.ASK_ADMIN_NEGATIVE)
        elif data == "ng:d":
            await asyncio.to_thread(store.clear_setting, "negative")
            await _show(msg, await _negative_view())
        # ——— Seed ———
        elif data == "sd":
            await _show(msg, await _seed_view())
        elif data == "sd:r":
            await asyncio.to_thread(store.set_setting, "seed", "random")
            await _show(msg, await _seed_view())
        elif data == "sd:f":
            await _ask_admin_input(msg, uid, INPUT_SEED, C.ASK_ADMIN_SEED)
        # ——— بازنشانی همه ———
        elif data == "sr":
            await asyncio.to_thread(store.reset_settings)
            await _show(msg, await _settings_view())
        elif data == "xx":
            if not await _cancel_admin_input(uid):
                await _show_text(msg, C.ADMIN_INPUT_CANCELLED)
        elif data == "tk:a":
            await _ask_admin_input(msg, uid, INPUT_TOKENS, C.ASK_ADMIN_TOKENS)
        elif data.startswith("tk:d:"):
            index = int(data.rsplit(":", 1)[1])
            if await asyncio.to_thread(store.remove_by_index, index):
                await _show(msg, await _tokens_view())
            else:
                await _show_text(msg, C.TOKEN_BAD)
        elif data == "tl:a":
            await _ask_admin_input(msg, uid, INPUT_TEMPLATE, C.ASK_ADMIN_TEMPLATE)
        elif data.startswith("tl:d:"):
            tid = int(data.rsplit(":", 1)[1])
            if await asyncio.to_thread(store.delete_template, tid):
                await _show(msg, await _templates_view())
            else:
                await _show_text(msg, C.TEMPLATE_BAD)
    except StoreError as e:
        await msg.answer(_store_error_text(e))
    return True


# ——————————————————— دستورها و رویدادها ———————————————————
def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()

    @dp.message(Command("start", "help"))
    async def cmd_start(m: Message):
        uid = m.from_user.id
        _forget_pending(uid)
        await _cancel_admin_input(uid)
        if await is_admin(uid):
            await m.answer(C.help_for(True), reply_markup=kb(C.admin_panel_rows()))
        else:
            await m.answer(C.help_for(False))

    @dp.message(Command("admin"))
    async def cmd_admin(m: Message, bot: Bot):
        uid = m.from_user.id
        _forget_pending(uid)
        await _cancel_admin_input(uid)
        if not cfg.ADMIN_SECRET:
            await m.answer(C.ADMIN_OFF)
            return
        args = (m.text or "").split(maxsplit=1)
        secret = args[1].strip() if len(args) > 1 else ""
        if secret:
            if secret != cfg.ADMIN_SECRET:
                await m.answer(C.ADMIN_BAD_SECRET)
                return
            try:
                await asyncio.to_thread(get_store().add_admin, uid)
            except StoreError as e:
                await m.answer(_store_error_text(e))
                return
            try:
                await bot.set_my_commands(
                    [BotCommand(command=c, description=d) for c, d in C.ADMIN_COMMANDS],
                    scope=BotCommandScopeChat(chat_id=m.chat.id),
                )
            except Exception as e:  # noqa: BLE001 - فقط منوی دستورها است
                log.warning("set_my_commands failed: %s", type(e).__name__)
            await m.answer(C.ADMIN_HELP, reply_markup=kb(C.admin_panel_rows()))
        elif not await is_admin(uid):
            await m.answer(C.ADMIN_NEED_SECRET)
        else:
            await _show_panel(m, edit=False)

    @dp.message(Command(*sorted(C.ADMIN_ONLY_CMDS)))
    async def cmd_admin_only(m: Message):
        uid = m.from_user.id
        cmd = (m.text or "").split()[0].lstrip("/").split("@")[0].lower()
        if not await is_admin(uid):
            await m.answer(C.USER_HELP)
            return
        _forget_pending(uid)
        await _cancel_admin_input(uid)
        args = (m.text or "").split(maxsplit=1)
        arg = args[1].strip() if len(args) > 1 else ""
        try:
            await _run_admin_command(m, cmd, arg, uid)
        except StoreError as e:
            await m.answer(_store_error_text(e))

    @dp.message(F.photo | F.document)
    async def on_image(m: Message, bot: Bot):
        mime = (m.document.mime_type or "") if m.document else ""
        if m.photo:
            file_id, suffix = m.photo[-1].file_id, ".jpg"
        elif m.document and mime.startswith("image"):
            file_id = m.document.file_id
            suffix = ".png" if mime == "image/png" else ".jpg"
        else:
            await m.answer(C.START_WITH_IMAGE)
            return
        uid = m.from_user.id
        _forget_pending(uid)
        await _cancel_admin_input(uid)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.close()
        try:
            await bot.download(file_id, destination=tmp.name)
        except Exception as e:  # noqa: BLE001 - دانلود از تلگرام
            log.error("download failed: %s: %s", type(e).__name__, e)
            _remove(tmp.name)
            await m.answer(C.ERR_DOWNLOAD)
            return
        try:
            templates = await asyncio.to_thread(get_store().templates)
        except StoreError as e:
            _remove(tmp.name)
            await m.answer(_store_error_text(e))
            return
        if templates:
            pending_image[uid] = tmp.name
            await m.answer(C.PHOTO_READY, reply_markup=kb(C.template_rows(templates)))
        else:
            awaiting_prompt[uid] = tmp.name
            await m.answer(C.PHOTO_NO_TEMPLATES)

    @dp.callback_query(F.data)
    async def on_callback(q: CallbackQuery, bot: Bot):
        uid = q.from_user.id
        data = q.data or ""
        try:
            if data.startswith("tpl:"):
                await _on_template_choice(bot, q, uid)
            elif data == "custom":
                await _on_custom(q, uid)
            elif data.startswith("mode:"):
                await _on_mode(bot, q, uid)
            else:
                if not await _on_admin_callback(q, uid):
                    await _safe_cb(q)
        except StoreError as e:
            await _safe_cb(q)
            await q.message.answer(_store_error_text(e))
        except Exception as e:  # noqa: BLE001 - هیچ کلیکی نباید بی‌جواب بماند
            log.error("callback failed (%s): %s: %s", data, type(e).__name__, e)
            await _safe_cb(q)
            await q.message.answer(C.ERR_GENERIC)

    @dp.message(F.text & ~F.text.startswith("/"))
    async def on_text(m: Message):
        uid = m.from_user.id
        text = (m.text or "").strip()
        item = admin_input.get(uid)
        if item and await is_admin(uid):
            kind, ask, asked_at = item
            if time.monotonic() - asked_at > INPUT_TTL_S:
                admin_input.pop(uid, None)
                await _show_text(ask, C.ADMIN_INPUT_CANCELLED)
                return
            else:
                try:
                    await _handle_admin_text(m, uid, kind, text, ask)
                except StoreError as e:
                    admin_input.pop(uid, None)
                    await m.answer(_store_error_text(e))
                return
        if uid in awaiting_prompt:
            if not text:
                await m.answer(C.PROMPT_EMPTY)
                return
            path = awaiting_prompt.pop(uid)
            awaiting_mode[uid] = (path, text)
            await m.answer(C.ASK_MODE, reply_markup=kb(C.mode_rows()))
            return
        await m.answer(C.START_WITH_IMAGE)

    return dp


# ——————————————————— دستورهای متنی مدیر ———————————————————
async def _run_admin_command(m: Message, cmd: str, arg: str, uid: int):
    store = get_store()
    if cmd == "status":
        await _show(m, await _status_view(), edit=False)
    elif cmd == "tokens":
        await _show(m, await _tokens_view(), edit=False)
    elif cmd == "addtoken":
        if not arg.startswith("hf_"):
            await m.answer(C.TOKEN_BAD_PREFIX)
            return
        ok = await asyncio.to_thread(store.add, arg)
        await m.answer(C.TOKEN_ADDED if ok else C.TOKEN_DUPLICATE)
    elif cmd == "addtokens":
        await _ask_admin_input(m, uid, INPUT_TOKENS, C.ASK_ADMIN_TOKENS + "\n\n" + C.ADMIN_CANCEL_HINT)
    elif cmd == "deltoken":
        if not arg.isdigit() or not await asyncio.to_thread(store.remove_by_index, int(arg) - 1):
            await m.answer(C.TOKEN_BAD)
            return
        await m.answer(C.TOKEN_DELETED)
    elif cmd == "templates":
        await _show(m, await _templates_view(), edit=False)
    elif cmd == "template_add":
        parsed = C.parse_template_args(arg)
        if not parsed:
            await m.answer(C.TEMPLATE_ADD_FORMAT)
            return
        new_id = await asyncio.to_thread(store.add_template, *parsed)
        await m.answer(C.rtl([C.b(f"✅ تمپلیت {new_id} ثبت شد.")]))
    elif cmd == "template_del":
        if not arg.isdigit() or not await asyncio.to_thread(store.delete_template, int(arg)):
            await m.answer(C.TEMPLATE_BAD)
            return
        await m.answer(C.TEMPLATE_DELETED)
    elif cmd == "settings":
        await _show(m, await _settings_view(), edit=False)
    elif cmd == "set":
        parsed = C.parse_set_args(arg)
        if not parsed:
            await m.answer(C.SET_FORMAT, reply_markup=kb(C.settings_rows(await asyncio.to_thread(store.settings))))
            return
        key, value = parsed
        ok, normalized = S.parse_setting(key, value)
        if not ok:
            await m.answer(C.rtl([C.esc(normalized)]))
            return
        await asyncio.to_thread(store.set_setting, key, normalized)
        text, markup = await _settings_view()
        await m.answer(
            C.rtl([C.b(f"✅ {key} = {C.esc(normalized)}")]) + "\n\n" + text,
            reply_markup=markup,
        )
    elif cmd == "reset_settings":
        await asyncio.to_thread(store.reset_settings)
        text, markup = await _settings_view()
        await m.answer(C.SETTINGS_RESET + "\n\n" + text, reply_markup=markup)


# ——————————————————— اجرا ———————————————————
async def main_polling():
    """اجرای ربات با long-polling. استثنا به بیرون پرتاب می‌شود تا app.py تصمیم بگیرد."""
    global POLLING_STARTED
    POLLING_STARTED = False
    if not cfg.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")
    # ذخیره‌سازی را همان اول و بیرون از حلقه‌ی رویداد بارگذاری می‌کنیم
    await ensure_store()
    bot = Bot(
        token=cfg.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher()
    try:
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in C.USER_COMMANDS]
        )
    except Exception as e:  # noqa: BLE001 - منوی دستورها نباید اجرای ربات را متوقف کند
        log.warning("set_my_commands failed: %s: %s", type(e).__name__, e)
    try:
        me = await bot.get_me()
        log.info("ربات تلگرام متصل شد: @%s", me.username)
    except Exception as e:  # noqa: BLE001 - polling خودش دوباره تلاش می‌کند
        log.warning("get_me failed: %s: %s", type(e).__name__, e)
    POLLING_STARTED = True
    await dp.start_polling(bot, handle_signals=False)
