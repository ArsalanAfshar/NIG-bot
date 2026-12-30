"""
client.py — ارتباط HTTP با Space مدل Qwen-Image 2.1 Uncensored Omni (Gradio 6)

جریان هر تولید:
  1) آپلود عکس ورودی:      POST {base}/gradio_api/upload
  2) فراخوانی endpoint:     POST {base}/gradio_api/call/v2/{api_name}
     بدنه: JSON با نام پارامترها، مثلاً {"prompt": "...", "mode": "..."}
  3) دریافت نتیجه (SSE):    GET  {base}/gradio_api/call/{api_name}/{event_id}
  4) دانلود خروجی:          GET  <url برگشتی>

نکته‌ی حیاتی: درخواست‌های Space (آپلود، فراخوانی، SSE، دانلود) با هدر
«X-HF-Authorization: Bearer <token>» می‌روند. پروکسی Hugging Face این هدر را می‌خواند و
حذف می‌کند: سهمیه‌ی ZeroGPU همان اکانت شمرده می‌شود، ولی خود توکن به کد Space نمی‌رسد.
(هدر «Authorization» به کد Space هم می‌رسد و نباید با توکن کاربر پر شود.)
اما APIهای خود Hub (خواندن سهمیه از huggingface.co/api/...) پشت آن پروکسی نیستند و
باید با هدر «Authorization: Bearer <token>» صدا زده شوند.

پارامترهای endpoint (build_payload) باید با تعریف تابع در Space یکی باشد. آن را از
صفحه‌ی «Use via API» همان Space یا آدرس {base}/gradio_api/info بخوانید و در صورت
تفاوت، فقط همین تابع را تغییر دهید.
"""

import json
import os
from typing import Optional, Tuple

import requests

import omni_bot.config as cfg

UPLOAD_TIMEOUT = 120
CALL_TIMEOUT = 30
SSE_TIMEOUT = 900  # تولید با حالت Quality ممکن است چند دقیقه طول بکشد
QUOTA_URL = "https://huggingface.co/api/spaces/zero-gpu/quota"


class OmniClientError(Exception):
    """خطای عمومی ارتباط با Space."""


class QuotaExceededError(OmniClientError):
    """سهمیه‌ی ZeroGPU این اکانت تمام شده است."""


def _headers(token: str) -> dict:
    """هدر تأیید هویت روی Spaces؛ پروکسی HF آن را می‌خواند و به Space نمی‌رساند."""
    return {"X-HF-Authorization": f"Bearer {token}"}


def _api_headers(token: str) -> dict:
    """هدر احراز هویت APIهای خود Hub (مثل endpoint سهمیه).

    این endpointها پشت پروکسی Space نیستند و فقط هدر «Authorization» را می‌شناسند.
    """
    return {"Authorization": f"Bearer {token}"}


def _endpoint_path(api_name: str) -> str:
    return api_name.lstrip("/")


def _is_quota_status(r) -> bool:
    """فقط روی پاسخ‌های غیرموفق بررسی می‌شود (پاسخ ۲۰۰ هرگز خطای سهمیه نیست)."""
    if r.status_code in (402, 429):
        return True
    if r.status_code == 200:
        return False
    text = (r.text or "")[:500].lower()
    return "quota" in text or "over quota" in text or "illegal duration" in text


def quota(token: str, timeout: float = 20) -> dict:
    """خواندن سهمیه‌ی ZeroGPU: شامل current (ثانیه‌ی باقی‌مانده) و resets_at."""
    r = requests.get(QUOTA_URL, headers=_api_headers(token), timeout=timeout)
    if _is_quota_status(r):
        raise QuotaExceededError(f"quota: {r.status_code}")
    if r.status_code != 200:
        raise OmniClientError(f"quota: HTTP {r.status_code}")
    return r.json()


def remaining_seconds(info: dict) -> int:
    try:
        return int(info.get("current", 0))
    except (TypeError, ValueError):
        return 0


def upload_image(file_path: str, token: str) -> str:
    """آپلود فایل و برگرداندن مسیر سمت سرور Gradio."""
    name = os.path.basename(file_path)
    with open(file_path, "rb") as fh:
        r = requests.post(
            f"{cfg.OMNI_SPACE_BASE}/gradio_api/upload",
            headers=_headers(token),
            files={"files": (name, fh, "image/png")},
            timeout=UPLOAD_TIMEOUT,
        )
    if _is_quota_status(r):
        raise QuotaExceededError(f"upload: {r.status_code}")
    if r.status_code != 200:
        raise OmniClientError(f"upload failed: HTTP {r.status_code}")
    data = r.json()
    if isinstance(data, list) and data:
        return data[0]
    raise OmniClientError("upload: پاسخ نامنتظره از Space")


def build_payload(
    image_server_path: Optional[str],
    prompt: str,
    mode_label: str,
    params: Optional[dict] = None,
) -> dict:
    """نام و مقدار پارامترهای endpoint. با تعریف تابع در Space هم‌خوان باشد.

    تصویر مرجع: اگر عکس نباشد None می‌شود (تولید از متن).
    params (از تنظیمات ادمین): size، negative_prompt، steps، true_cfg_scale، seed.
    کلیدهای steps / true_cfg_scale / seed فقط وقتی فرستاده می‌شوند که در params باشند.
    """
    image = None
    if image_server_path:
        image = {"path": image_server_path, "meta": {"_type": "gradio.FileData"}}
    payload = {
        "prompt": prompt,
        "image": image,
        "mode": mode_label,
        "negative_prompt": cfg.OMNI_NEGATIVE_PROMPT,
        "size": cfg.OMNI_SIZE,
    }
    for key in ("size", "negative_prompt", "steps", "true_cfg_scale", "seed"):
        if params and key in params and params[key] is not None:
            payload[key] = params[key]
    return payload


def start_call(
    image_server_path: Optional[str],
    prompt: str,
    mode_label: str,
    token: str,
    params: Optional[dict] = None,
) -> str:
    """شروع تولید با ورودی‌های اسم‌دار (call/v2). خروجی: event_id."""
    r = requests.post(
        f"{cfg.OMNI_SPACE_BASE}/gradio_api/call/v2/{_endpoint_path(cfg.OMNI_API_NAME)}",
        headers={**_headers(token), "Content-Type": "application/json"},
        json=build_payload(image_server_path, prompt, mode_label, params),
        timeout=CALL_TIMEOUT,
    )
    if _is_quota_status(r):
        raise QuotaExceededError(f"call: {r.status_code}")
    if r.status_code != 200:
        raise OmniClientError(f"call failed: HTTP {r.status_code} {r.text[:200]}")
    event_id = (r.json() or {}).get("event_id")
    if not event_id:
        raise OmniClientError("event_id دریافت نشد")
    return event_id


def _url_of(v) -> Optional[str]:
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return v.get("url") or v.get("path")
    return None


def parse_complete(data) -> Optional[str]:
    """استخراج URL تصویر از داده‌ی رویداد complete (لیست یا دیکشنری)."""
    items = data if isinstance(data, list) else [data]
    for item in items:
        url = _url_of(item)
        if url:
            return url
    return None


def wait_result(event_id: str, token: str) -> str:
    """خواندن SSE تا رویداد complete. خروجی: URL تصویر."""
    url = f"{cfg.OMNI_SPACE_BASE}/gradio_api/call/{_endpoint_path(cfg.OMNI_API_NAME)}/{event_id}"
    with requests.get(url, headers=_headers(token), stream=True, timeout=SSE_TIMEOUT) as r:
        if _is_quota_status(r):
            raise QuotaExceededError(f"sse: {r.status_code}")
        if r.status_code != 200:
            raise OmniClientError(f"sse failed: HTTP {r.status_code}")
        event, data_lines = None, []
        for line in r.iter_lines(decode_unicode=True):
            if line is None:
                continue
            if line == "":
                # پایان یک رویداد
                if event == "error":
                    msg = "\n".join(data_lines)[:300]
                    if "quota" in msg.lower():
                        raise QuotaExceededError(msg)
                    raise OmniClientError(f"خطای Space: {msg}")
                if event == "complete" and data_lines:
                    try:
                        payload = json.loads("\n".join(data_lines))
                    except json.JSONDecodeError:
                        payload = None
                    found = parse_complete(payload)
                    if found:
                        return found
                    raise OmniClientError("رویداد complete بدون تصویر بود")
                event, data_lines = None, []
                continue
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:"):].strip())
    raise OmniClientError("اتصال قبل از پایان تولید بسته شد")


def download(image_url: str, token: str, dest_path: str) -> str:
    """دانلود تصویر خروجی با هدر Bearer."""
    url = cfg.OMNI_SPACE_BASE + image_url if image_url.startswith("/") else image_url
    r = requests.get(url, headers=_headers(token), stream=True, timeout=UPLOAD_TIMEOUT)
    if _is_quota_status(r):
        raise QuotaExceededError(f"download: {r.status_code}")
    if r.status_code != 200:
        raise OmniClientError(f"download failed: HTTP {r.status_code}")
    with open(dest_path, "wb") as fh:
        for chunk in r.iter_content(8192):
            fh.write(chunk)
    return dest_path


def generate(
    token: str,
    prompt: str,
    mode_label: str,
    input_path: Optional[str],
    out_path: str,
    params: Optional[dict] = None,
) -> Tuple[str, Optional[str]]:
    """
    یک تولید کامل با یک توکن. خروجی: (مسیر فایل خروجی، شناسه‌ی رویداد).
    خطای سهمیه به‌صورت QuotaExceededError بالا می‌آید تا مسیریاب توکن بعدی را امتحان کند.
    params: تنظیمات ادمین (size، steps، true_cfg_scale، negative_prompt، seed).
    """
    server_path = upload_image(input_path, token) if input_path else None
    event_id = start_call(server_path, prompt, mode_label, token, params)
    image_url = wait_result(event_id, token)
    return download(image_url, token, out_path), event_id
