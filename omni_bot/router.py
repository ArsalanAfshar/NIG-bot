"""
router.py — انتخاب اکانت HF با بیشترین سهمیه‌ی باقی‌مانده

  • سهمیه‌ی همه‌ی توکن‌ها خوانده می‌شود و توکنی انتخاب می‌شود که
    remaining آن از سقف رزرو یک تولید بیشتر باشد.
  • اگر خطای سهمیه برگردد، همان توکن برای این تولید کنار گذاشته می‌شود
    و توکن بعدی امتحان می‌شود.
  • اگر هیچ اکانتی سهمیه‌ی کافی نداشته باشد، NoQuotaError برمی‌گردد.
"""

import asyncio
from typing import Callable, Iterable, List, Optional, Tuple

import omni_bot.client as client


class NoQuotaError(RuntimeError):
    """هیچ اکانتی سهمیه‌ی کافی برای این تولید ندارد."""


def select_best(rows: Iterable[Tuple[int, int]], reserve: int) -> int:
    """
    تابع خالص: از (index, remaining)، ایندکس بهترین توکن را برمی‌گرداند.
    فقط توکن‌هایی با remaining >= reserve مجازند. در غیر این صورت -1.
    """
    valid = [(i, r) for i, r in rows if r >= reserve]
    if not valid:
        return -1
    valid.sort(key=lambda x: x[1], reverse=True)
    return valid[0][0]


async def _read_remaining(token: str, quota_fn: Callable) -> int:
    try:
        info = await asyncio.to_thread(quota_fn, token)
        return client.remaining_seconds(info)
    except Exception:
        return -1


async def choose_token(
    tokens: List[str],
    reserve: int,
    exclude: Optional[set] = None,
    quota_fn: Callable = client.quota,
) -> Tuple[int, str, int]:
    """
    خروجی: (index, token, remaining). اگر کسی نبود NoQuotaError.
    index همان ایندکس در لیست tokens است.
    """
    exclude = exclude or set()
    candidates = [i for i in range(len(tokens)) if i not in exclude]
    values = await asyncio.gather(*[_read_remaining(tokens[i], quota_fn) for i in candidates])
    rows = list(zip(candidates, values))
    best = select_best(rows, reserve)
    if best >= 0:
        remaining = dict(rows)[best]
        return best, tokens[best], remaining
    # هیچ سهمیه‌ی معلومی بالای رزرو نبود. اگر خواندن سهمیه‌ی همه خطا داده باشد
    # (مثلاً قطعی موقت شبکه)، «تمام شدن سهمیه» اعلام نمی‌کنیم؛ همان توکن‌ها را
    # امتحان می‌کنیم تا خود Space تصمیم بگیرد (خطای واقعی سهمیه QuotaExceededError است).
    unknown = [i for i, r in rows if r < 0]
    if unknown and all(r < 0 for _i, r in rows):
        return unknown[0], tokens[unknown[0]], -1
    raise NoQuotaError("هیچ اکانتی سهمیه‌ی کافی ندارد.")
