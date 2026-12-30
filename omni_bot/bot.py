"""
bot.py — ربات تلگرام Omni (aiogram 3، long-polling)

جریان کاربر:
  1) عکس را می‌فرستد (به‌صورت عکس یا فایل).
  2) یکی از دو حالت را انتخاب می‌کند:
       • تمپلیت آماده (ساده): همان لحظه با حالت سریع ساخته می‌شود.
       • پرامپت دلخواه (حرفه‌ای): پرامپت را می‌نویسد، سپس حالت سریع یا کیفیت را انتخاب می‌کند.
  3) خروجی به‌صورت فایل JPG ارسال می‌شود.

دستورات مدیریتی فقط برای ادمین (پس از /admin <رمز>) نمایش و اجرا می‌شوند.
"""

import asyncio
import logging
import os
import tempfile
from typing import Dict, Optional, Tuple

from aiogram import Bot, Dispatcher, F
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
RLM = C.RLM

_store: Optional[TokenStore] = None
# وضعیت گفت‌وگو در حافظه (برای هر کاربر)
pending_image: Dict[int, str] = {}                 # عکس دریافت‌شده، منتظر انتخاب حالت
awaiting_prompt: Dict[int, str] = {}               # عکس، منتظر پرامپت متنی
awaiting_mode: Dict[int, Tuple[str, str]] = {}     # (مسیر عکس، پرامپت) منتظر انتخاب سرعت
pending_addtokens: set = set()                     # ادمین‌هایی که منتظر فهرست توکن‌اند

JOB_SEM: Optional[asyncio.Semaphore] = None


def get_store() -> TokenStore:
    global _store
    if _store is None:
        _store = TokenStore()
    return _store


def is_admin(user_id: int) -> bool:
    if not cfg.ADMIN_SECRET:
        return False  # بدون رمز، هیچ‌کس مدیر نیست
    try:
        return get_store().is_admin_id(user_id)
    except StoreError:
        return False


def _text(s: str) -> str:
    return RLM + s


def _template_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=t["title"], callback_data=f"tpl:{t['id']}")]
        for t in get_store().templates()
    ]
    rows.append([InlineKeyboardButton(text="✍️ پرامپت دلخواه", callback_data="custom")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _mode_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚡ سریع", callback_data="mode:turbo"),
        InlineKeyboardButton(text="🎯 کیفیت بالاتر", callback_data="mode:quality"),
    ]])


def _to_jpg(path: str) -> str:
    from PIL import Image

    out = os.path.splitext(path)[0] + ".result.jpg"
    with Image.open(path) as im:
        im.convert("RGB").save(out, "JPEG", quality=95)
    return out


def _mode_label(mode: str) -> str:
    return cfg.OMNI_MODE_QUALITY if mode == "quality" else cfg.OMNI_MODE_TURBO


async def run_job(message: Message, user_id: int, input_path: str, prompt: str, mode: str):
    """تولید یک تصویر با مسیریاب توکن و ارسال خروجی."""
    global JOB_SEM
    if JOB_SEM is None:
        JOB_SEM = asyncio.Semaphore(max(1, cfg.MAX_CONCURRENT_JOBS))
    chat_id = message.chat.id
    status = await message.answer(_text("در حال ساخت تصویر…"))
    out_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
    out_tmp.close()
    result_path = None
    try:
        async with JOB_SEM:
            tokens = get_store().plain_tokens()
            if not tokens:
                raise NoQuotaError("هیچ توکنی ثبت نشده است.")
            exclude: set = set()
            done = False
            last_err = ""
            while not done:
                idx, token, remaining = await choose_token(
                    tokens, cfg.OMNI_RESERVE_SECONDS, exclude
                )
                params = S.resolve(get_store().settings(), input_path, mode)
                try:
                    await asyncio.to_thread(
                        client.generate, token, prompt, _mode_label(mode),
                        input_path, out_tmp.name, params,
                    )
                    done = True
                except client.QuotaExceededError as e:
                    exclude.add(idx)
                    last_err = str(e)
                    log.info("quota exhausted on account #%s", idx + 1)
            result_path = await asyncio.to_thread(_to_jpg, out_tmp.name)

        await message.answer_document(
            FSInputFile(result_path, filename="result.jpg"),
            caption=_text("تصویر شما آماده است ✅"),
        )
        try:
            await status.delete()
        except Exception:
            pass
    except NoQuotaError as e:
        msg = "ظرفیت امروز ربات تمام شده است. لطفاً بعداً دوباره امتحان کنید."
        if is_admin(user_id):
            msg += f"\n({e})"
        await status.edit_text(_text(msg))
    except Exception as e:  # خطای عمومی: پیام کلی برای کاربر، جزئیات برای ادمین و لاگ
        log.error("generation failed: %s: %s", type(e).__name__, e)
        msg = "ساخت تصویر انجام نشد. لطفاً دوباره تلاش کنید."
        if is_admin(user_id):
            msg += f"\nجزئیات: {type(e).__name__}: {str(e)[:300]}"
        await status.edit_text(_text(msg))
    finally:
        for p in (input_path, out_tmp.name, result_path):
            if p:
                try:
                    os.remove(p)
                except OSError:
                    pass


# ——————————————————— دستورات ———————————————————
async def _admin_only_reply(message: Message):
    await message.answer(C.USER_HELP)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()

    @dp.message(Command("start", "help"))
    async def cmd_start(m: Message):
        await m.answer(C.help_for(is_admin(m.from_user.id)))

    @dp.message(Command("admin"))
    async def cmd_admin(m: Message, bot: Bot):
        if not cfg.ADMIN_SECRET:
            await m.answer(_text("این قابلیت فعال نیست."))
            return
        args = (m.text or "").split(maxsplit=1)
        if len(args) < 2 or args[1].strip() != cfg.ADMIN_SECRET:
            await m.answer(_text("رمز نادرست است."))
            return
        try:
            get_store().add_admin(m.from_user.id)
        except StoreError as e:
            await m.answer(_text(f"خطا در ذخیره‌ی دسترسی: {e}"))
            return
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in C.ADMIN_COMMANDS],
            scope=BotCommandScopeChat(chat_id=m.chat.id),
        )
        await m.answer(C.help_for(True))

    @dp.message(Command(*[c for c, _ in C.ADMIN_COMMANDS if c in C.ADMIN_ONLY_CMDS]))
    async def cmd_admin_only(m: Message):
        uid = m.from_user.id
        cmd = (m.text or "").split()[0].lstrip("/").split("@")[0].lower()
        if not is_admin(uid):
            await _admin_only_reply(m)
            return
        if cmd != "addtokens":
            pending_addtokens.discard(uid)
        args = (m.text or "").split(maxsplit=1)
        arg = args[1].strip() if len(args) > 1 else ""
        try:
            await _run_admin_command(m, cmd, arg, uid)
        except StoreError as e:
            await m.answer(_text(f"خطای ذخیره‌سازی: {e}"))

    @dp.message(lambda m: bool(m.photo) or bool(
        m.document and m.document.mime_type and m.document.mime_type.startswith("image")))
    async def on_image(m: Message, bot: Bot):
        if m.photo:
            file_id, suffix = m.photo[-1].file_id, ".jpg"
        else:
            file_id = m.document.file_id
            suffix = ".png" if m.document.mime_type == "image/png" else ".jpg"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.close()
        await bot.download(file_id, destination=tmp.name)
        uid = m.from_user.id
        _forget_pending(uid)
        pending_image[uid] = tmp.name
        await m.answer(_text("عکس دریافت شد. یکی از گزینه‌ها را انتخاب کنید:"),
                       reply_markup=_template_keyboard())

    @dp.callback_query(F.data.startswith("tpl:"))
    async def on_template(q: CallbackQuery):
        uid = q.from_user.id
        path = pending_image.pop(uid, None)
        await q.answer()
        if not path:
            await q.message.answer(_text("ابتدا یک عکس بفرستید."))
            return
        tpl = get_store().get_template(int(q.data.split(":", 1)[1]))
        if not tpl:
            await q.message.answer(_text("این تمپلیت دیگر وجود ندارد. دوباره عکس را بفرستید."))
            return
        await run_job(q.message, uid, path, tpl["prompt"], "turbo")

    @dp.callback_query(F.data == "custom")
    async def on_custom(q: CallbackQuery):
        uid = q.from_user.id
        path = pending_image.pop(uid, None)
        await q.answer()
        if not path:
            await q.message.answer(_text("ابتدا یک عکس بفرستید."))
            return
        awaiting_prompt[uid] = path
        await q.message.answer(_text("پرامپت خود را بنویسید:"))

    @dp.callback_query(F.data.startswith("mode:"))
    async def on_mode(q: CallbackQuery):
        uid = q.from_user.id
        item = awaiting_mode.pop(uid, None)
        await q.answer()
        if not item:
            await q.message.answer(_text("لطفاً دوباره عکس و پرامپت را بفرستید."))
            return
        path, prompt = item
        mode = "quality" if q.data.endswith("quality") else "turbo"
        await run_job(q.message, uid, path, prompt, mode)

    @dp.message(lambda m: bool(m.text) and not m.text.startswith("/"))
    async def on_text(m: Message):
        uid = m.from_user.id
        if uid in pending_addtokens and is_admin(uid):
            try:
                await m.answer(_text(_add_many_text(m.text)))
            except StoreError as e:
                await m.answer(_text(f"خطای ذخیره‌سازی: {e}"))
            pending_addtokens.discard(uid)
            return
        if uid in awaiting_prompt:
            prompt = (m.text or "").strip()
            if not prompt:
                await m.answer(_text("پرامپت خالی است. دوباره بنویسید."))
                return
            path = awaiting_prompt.pop(uid)
            awaiting_mode[uid] = (path, prompt)
            await m.answer(_text("حالت ساخت را انتخاب کنید:"), reply_markup=_mode_keyboard())
            return
        await m.answer(_text("برای شروع، یک عکس بفرستید."))

    return dp


def _forget_pending(uid: int):
    for d in (pending_image, awaiting_prompt):
        old = d.pop(uid, None)
        if old:
            try:
                os.remove(old)
            except OSError:
                pass
    awaiting_mode.pop(uid, None)
    pending_addtokens.discard(uid)


def _add_many_text(content: str) -> str:
    tokens = [line.strip() for line in (content or "").splitlines() if line.strip()]
    valid = [t for t in tokens if t.startswith("hf_")]
    invalid = len(tokens) - len(valid)
    added, dup = get_store().add_many(valid)
    return (f"افزوده شد: {added}\nتکراری: {dup}\nنامعتبر (بدون hf_): {invalid}")


async def _run_admin_command(m: Message, cmd: str, arg: str, uid: int):
    if cmd == "status":
        s_now = S.normalize(get_store().settings())
        await m.answer(_text(
            f"توکن‌ها: {get_store().count()}\n"
            f"تمپلیت‌ها: {len(get_store().templates())}\n"
            f"رزرو هر تولید: {cfg.OMNI_RESERVE_SECONDS} ثانیه\n"
            f"نسبت تصویر: {s_now['size']}\n"
            f"steps: {s_now['steps']} | CFG: {s_now['cfg']} | seed: {s_now['seed']}\n"
            f"Space: {cfg.OMNI_SPACE_BASE}"
        ))
    elif cmd == "tokens":
        tokens = get_store().plain_tokens()
        items = []
        for i, t in enumerate(tokens, 1):
            rem = "?"
            try:
                info = await asyncio.to_thread(client.quota, t)
                rem = f"{client.remaining_seconds(info)}s"
            except Exception:
                rem = "خطا"
            items.append({"id": i, "mask": f"{mask(t)}  ({rem})"})
        await m.answer(C.format_tokens(items, len(tokens)))
    elif cmd == "addtoken":
        if not arg.startswith("hf_"):
            await m.answer(_text("توکن باید با hf_ شروع شود."))
            return
        ok = get_store().add(arg)
        await m.answer(_text("توکن افزوده شد." if ok else "این توکن قبلاً ثبت شده است."))
    elif cmd == "addtokens":
        pending_addtokens.add(uid)
        await m.answer(_text("فهرست توکن‌ها را بفرستید (هر خط یکی). برای لغو، هر دستور دیگری بزنید."))
    elif cmd == "deltoken":
        if not arg.isdigit() or not get_store().remove_by_index(int(arg) - 1):
            await m.answer(_text("شماره‌ی توکن نامعتبر است. با /tokens فهرست را ببینید."))
            return
        await m.answer(_text("توکن حذف شد."))
    elif cmd == "templates":
        await m.answer(C.format_templates(get_store().templates()))
    elif cmd == "template_add":
        parsed = C.parse_template_args(arg)
        if not parsed:
            await m.answer(_text("قالب درست: /template_add عنوان | پرامپت"))
            return
        new_id = get_store().add_template(*parsed)
        await m.answer(_text(f"تمپلیت {new_id} ثبت شد."))
    elif cmd == "template_del":
        if not arg.isdigit() or not get_store().delete_template(int(arg)):
            await m.answer(_text("شماره‌ی تمپلیت نامعتبر است. با /templates فهرست را ببینید."))
            return
        await m.answer(_text("تمپلیت حذف شد."))
    elif cmd == "settings":
        await m.answer(C.format_settings(get_store().settings()))
    elif cmd == "set":
        parsed = C.parse_set_args(arg)
        if not parsed:
            await m.answer(_text("قالب درست: /set <کلید> <مقدار> — مثال: /set size 2:3"))
            return
        key, value = parsed
        ok, normalized = S.parse_setting(key, value)
        if not ok:
            await m.answer(_text(normalized))
            return
        get_store().set_setting(key, normalized)
        await m.answer(_text(
            f"ذخیره شد: {key} = {normalized}\n"
            + C.format_settings(get_store().settings())
        ))
    elif cmd == "reset_settings":
        get_store().reset_settings()
        await m.answer(_text("تنظیمات به پیش‌فرض برگشت.") + "\n\n"
                       + C.format_settings(get_store().settings()))


async def main_polling():
    """اجرای ربات با long-polling. استثنا به بیرون پرتاب می‌شود تا app.py تصمیم بگیرد."""
    if not cfg.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")
    bot = Bot(token=cfg.BOT_TOKEN)
    dp = build_dispatcher()
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in C.USER_COMMANDS])
    me = await bot.get_me()
    log.info("ربات تلگرام متصل شد: @%s", me.username)
    await dp.start_polling(bot, handle_signals=False)
