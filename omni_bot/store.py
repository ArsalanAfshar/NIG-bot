"""
store.py — ذخیره‌ی رمزنگاری‌شده‌ی توکن‌های HF، ادمین‌ها و تمپلیت‌های پرامپت

قوانین ایمنی (مشابه ربات آپ‌اسکیل):
  • اگر بارگذاری از Dataset شکست بخورد، هیچ ذخیره‌ای انجام نمی‌شود
    (تا فایل سالم با یک مخزن خالی بازنویسی نشود).
  • اگر کلید رمزنگاری با داده‌ها نخواند، خطای صریح داده می‌شود.
  • متن توکن هرگز در لاگ یا پیام نشان داده نمی‌شود (فقط ۴ رقم آخر).

فرمت فایل ذخیره‌شده (نسخه ۳):
    {"v": 3, "admins": [...], "templates": [{"id", "title", "prompt"}, ...],
     "tokens": [{"hash": "...", "enc": "..."}, ...],
     "settings": {"size": "...", "steps": "...", ...}}
"""

import base64
import contextlib
import hashlib
import json
import os
import tempfile
import threading
from typing import Callable, ContextManager, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken

import omni_bot.config as cfg

STORE_FILENAME = "omni_store.enc.json"

Backend = Tuple[Callable[[], Optional[str]], Callable[[str], None]]


class StoreError(RuntimeError):
    """خطای ذخیره‌سازی (پیام قابل نمایش)."""


def _fernet() -> Fernet:
    digest = hashlib.sha256(cfg.TOKEN_ENCRYPTION_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def mask(token: str) -> str:
    t = token.strip()
    return "…" + t[-4:] if len(t) >= 4 else "…" + t


def _hf_backend() -> Backend:
    from huggingface_hub import hf_hub_download, upload_file
    from huggingface_hub.utils import EntryNotFoundError

    repo_id, token = cfg.STORE_DATASET, cfg.STORE_HF_TOKEN

    def load_raw() -> Optional[str]:
        try:
            p = hf_hub_download(
                repo_id=repo_id, filename=STORE_FILENAME, repo_type="dataset",
                token=token, force_download=True,
            )
        except EntryNotFoundError:
            return None  # مخزن تازه است
        except Exception as e:
            raise StoreError(
                f"خواندن Dataset «{repo_id}» ممکن نشد: {type(e).__name__}. "
                "نام Dataset و دسترسی STORE_HF_TOKEN را بررسی کنید."
            ) from e
        with open(p, "r", encoding="utf-8") as fh:
            return fh.read()

    def save_raw(data: str):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            upload_file(
                repo_id=repo_id, repo_type="dataset", path_in_repo=STORE_FILENAME,
                path_or_fileobj=tmp_path, token=token, commit_message="update store",
            )
        except Exception as e:
            raise StoreError(
                f"ذخیره در Dataset «{repo_id}» ناموفق بود: {type(e).__name__}."
            ) from e
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    return load_raw, save_raw


class TokenStore:
    """توکن‌ها، ادمین‌ها و تمپلیت‌ها با پشتیبان پایدار."""

    def __init__(self, backend: Optional[Backend] = None):
        if not cfg.TOKEN_ENCRYPTION_KEY:
            raise StoreError("TOKEN_ENCRYPTION_KEY تنظیم نشده است.")
        self._fk = _fernet()
        if backend is None:
            if not (cfg.STORE_HF_TOKEN and cfg.STORE_DATASET):
                raise StoreError("STORE_HF_TOKEN و STORE_DATASET باید تنظیم شوند.")
            backend = _hf_backend()
        self._load_raw, self._save_raw = backend
        # همه‌ی دسترسی‌ها یک‌به‌یک انجام می‌شوند (ربات در نخ پس‌زمینه اجرا می‌شود)
        self._lock = threading.RLock()
        self._plain: List[str] = []
        self._hashes: List[str] = []
        self._admins: set = set()
        self._templates: List[dict] = []
        self._settings: dict = {}
        self._load()

    # ———————————————— بارگذاری و ذخیره ————————————————
    def _load(self):
        raw = self._load_raw()
        self._plain, self._hashes, self._admins, self._templates = [], [], set(), []
        self._settings = {}
        if not raw or not raw.strip():
            return
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as e:
            raise StoreError("فایل ذخیره خراب است (JSON نامعتبر).") from e

        items = doc.get("tokens", [])
        failed = 0
        for item in items:
            try:
                plain = self._fk.decrypt(item["enc"].encode("utf-8")).decode("utf-8")
            except (InvalidToken, KeyError, TypeError, ValueError):
                failed += 1
                continue
            self._plain.append(plain)
            self._hashes.append(item.get("hash") or token_hash(plain))

        if items and failed == len(items):
            raise StoreError(
                "هیچ توکنی با TOKEN_ENCRYPTION_KEY فعلی باز نشد. "
                "اگر کلید را عوض کرده‌اید، کلید قبلی را برگردانید."
            )
        if failed:
            raise StoreError(f"{failed} توکن با کلید فعلی باز نشد؛ ذخیره متوقف شد.")

        self._admins = {int(x) for x in doc.get("admins", [])}
        self._templates = [
            {"id": int(t["id"]), "title": str(t["title"]), "prompt": str(t["prompt"])}
            for t in doc.get("templates", [])
        ]
        saved_settings = doc.get("settings")
        if isinstance(saved_settings, dict):
            self._settings = {str(k): str(v) for k, v in saved_settings.items()}

    def _save(self):
        doc = {
            "v": 3,
            "admins": sorted(self._admins),
            "templates": self._templates,
            "settings": dict(self._settings),
            "tokens": [
                {"hash": h, "enc": self._fk.encrypt(t.encode("utf-8")).decode("utf-8")}
                for t, h in zip(self._plain, self._hashes)
            ],
        }
        self._save_raw(json.dumps(doc, ensure_ascii=False))

    def _snapshot(self) -> tuple:
        return (
            list(self._plain),
            list(self._hashes),
            set(self._admins),
            [dict(t) for t in self._templates],
            dict(self._settings),
        )

    def _restore(self, snapshot: tuple):
        (
            self._plain,
            self._hashes,
            self._admins,
            self._templates,
            self._settings,
        ) = snapshot

    def locked(self) -> ContextManager:
        """دسترسی انحصاری به ذخیره‌سازی (برای پروب دوره‌ای خواندن از Dataset)."""
        return self._lock

    def reload(self):
        """خواندن دوباره‌ی فایل ذخیره از Dataset.

        اگر خواندن شکست بخورد، وضعیت فعلی دست‌نخورده می‌ماند تا ربات از کار نیفتد.
        """
        with self._lock:
            snapshot = self._snapshot()
            try:
                self._load()
            except BaseException:
                self._restore(snapshot)
                raise

    @contextlib.contextmanager
    def _mutation(self):
        """هر تغییر در حافظه را بلافاصله ذخیره می‌کند؛ اگر ذخیره شکست خورد،
        حافظه به حالت قبلی برمی‌گردد تا چیزی که ذخیره نشده «فعال» به نظر نرسد."""
        with self._lock:
            snapshot = self._snapshot()
            try:
                yield
                self._save()
            except BaseException:
                self._restore(snapshot)
                raise

    # ———————————————— ادمین‌ها ————————————————
    def is_admin_id(self, user_id: int) -> bool:
        with self._lock:
            return int(user_id) in self._admins

    def add_admin(self, user_id: int):
        with self._mutation():
            self._admins.add(int(user_id))

    # ———————————————— توکن‌ها ————————————————
    def add(self, token: str) -> bool:
        token = (token or "").strip()
        if not token:
            return False
        h = token_hash(token)
        if h in self._hashes:
            return False
        with self._mutation():
            self._plain.append(token)
            self._hashes.append(h)
        return True

    def add_many(self, tokens: List[str]) -> Tuple[int, int]:
        """همه را یک‌جا اضافه و یک‌بار ذخیره می‌کند؛ خروجی: (افزوده‌شده، تکراری)."""
        added = skipped = 0
        new_plain: List[str] = []
        new_hashes: List[str] = []
        for t in tokens:
            t = (t or "").strip()
            if not t:
                continue
            h = token_hash(t)
            if h in self._hashes or h in new_hashes:
                skipped += 1
                continue
            new_plain.append(t)
            new_hashes.append(h)
            added += 1
        if added:
            with self._mutation():
                self._plain.extend(new_plain)
                self._hashes.extend(new_hashes)
        return added, skipped

    def remove_by_index(self, index: int) -> bool:
        if index < 0 or index >= len(self._plain):
            return False
        with self._mutation():
            del self._plain[index]
            del self._hashes[index]
        return True

    def count(self) -> int:
        with self._lock:
            return len(self._plain)

    def plain_tokens(self) -> List[str]:
        with self._lock:
            return list(self._plain)

    # ———————————————— تمپلیت‌ها ————————————————
    def templates(self) -> List[dict]:
        with self._lock:
            return [dict(t) for t in self._templates]

    def get_template(self, template_id: int) -> Optional[dict]:
        with self._lock:
            for t in self._templates:
                if t["id"] == template_id:
                    return dict(t)
        return None

    def add_template(self, title: str, prompt: str) -> int:
        new_id = max((t["id"] for t in self._templates), default=0) + 1
        with self._mutation():
            self._templates.append({"id": new_id, "title": title, "prompt": prompt})
        return new_id

    def delete_template(self, template_id: int) -> bool:
        if not any(t["id"] == template_id for t in self._templates):
            return False
        with self._mutation():
            self._templates = [t for t in self._templates if t["id"] != template_id]
        return True

    # ———————————————— تنظیمات ساخت تصویر ————————————————
    def settings(self) -> dict:
        """کپی تنظیمات ذخیره‌شده (فقط کلیدهای ذخیره‌شده؛ پیش‌فرض‌ها در settings.py)."""
        with self._lock:
            return dict(self._settings)

    def set_setting(self, key: str, value: str):
        with self._mutation():
            self._settings[str(key)] = str(value)

    def clear_setting(self, key: str) -> bool:
        with self._lock:
            if key not in self._settings:
                return False
            with self._mutation():
                del self._settings[key]
        return True

    def reset_settings(self):
        with self._mutation():
            self._settings = {}
