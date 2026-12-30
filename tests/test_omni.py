"""تست‌های ربات Omni: ذخیره‌سازی امن، مسیریاب سهمیه، تشخیص خطا، و جداسازی نمای کاربر/ادمین."""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("TOKEN_ENCRYPTION_KEY", "omni-test-master-key-1234567890")
os.environ.setdefault("ADMIN_SECRET", "omni-admin-secret-for-tests")

import pytest  # noqa: E402

import omni_bot.client as client  # noqa: E402
import omni_bot.commands as C  # noqa: E402
import omni_bot.config as cfg  # noqa: E402
from omni_bot.router import NoQuotaError, choose_token, select_best  # noqa: E402
from omni_bot.store import StoreError, TokenStore  # noqa: E402


class MemoryBackend:
    """ذخیره‌ی حافظه‌ای برای تست (به‌جای Dataset)."""

    def __init__(self, initial=None):
        self.data = initial
        self.saves = 0

    def load(self):
        return self.data

    def save(self, raw):
        self.saves += 1
        self.data = raw

    def pair(self):
        return self.load, self.save


# ——————————————— ذخیره‌سازی ———————————————
def test_store_round_trip_tokens_admins_templates():
    backend = MemoryBackend()
    s = TokenStore(backend=backend.pair())
    assert s.add("hf_aaaa1111") is True
    assert s.add("hf_aaaa1111") is False  # تکراری
    s.add_admin(42)
    tid = s.add_template("عکس انیمه", "anime style portrait")

    again = TokenStore(backend=backend.pair())
    assert again.plain_tokens() == ["hf_aaaa1111"]
    assert again.is_admin_id(42)
    assert again.get_template(tid)["title"] == "عکس انیمه"


def test_wrong_key_never_overwrites_store(monkeypatch):
    backend = MemoryBackend()
    TokenStore(backend=backend.pair()).add("hf_secret0001")
    saved_before = backend.saves
    raw_before = backend.data

    monkeypatch.setattr(cfg, "TOKEN_ENCRYPTION_KEY", "a-different-key-entirely-xyz")
    with pytest.raises(StoreError):
        TokenStore(backend=backend.pair())
    assert backend.saves == saved_before
    assert backend.data == raw_before


def test_failed_load_blocks_save():
    def broken_load():
        raise StoreError("شبکه قطع است")

    s = None
    with pytest.raises(StoreError):
        s = TokenStore(backend=(broken_load, lambda raw: None))
    assert s is None


def test_delete_template_and_token():
    backend = MemoryBackend()
    s = TokenStore(backend=backend.pair())
    s.add("hf_one00001")
    s.add("hf_two00002")
    tid = s.add_template("t", "p")
    assert s.remove_by_index(0) is True
    assert s.plain_tokens() == ["hf_two00002"]
    assert s.delete_template(tid) is True
    assert s.delete_template(tid) is False


# ——————————————— مسیریاب سهمیه ———————————————
def test_select_best_respects_reserve():
    rows = [(0, 50), (1, 300), (2, 200)]
    assert select_best(rows, reserve=120) == 1
    assert select_best([(0, 50)], reserve=120) == -1


def test_choose_token_skips_exhausted_and_errors():
    tokens = ["hf_a", "hf_b", "hf_c"]
    values = {"hf_a": {"current": 60}, "hf_b": {"current": 500}, "hf_c": None}

    def fake_quota(token):
        if values[token] is None:
            raise RuntimeError("network")
        return values[token]

    idx, tok, rem = asyncio.run(choose_token(tokens, 120, quota_fn=fake_quota))
    assert (idx, tok, rem) == (1, "hf_b", 500)


def test_choose_token_excluded_and_none_left():
    tokens = ["hf_a"]
    with pytest.raises(NoQuotaError):
        asyncio.run(choose_token(tokens, 120, exclude={0}, quota_fn=lambda t: {"current": 999}))


# ——————————————— Space و پاسخ‌ها ———————————————
def test_quota_status_ignores_successful_body_with_word_quota():
    class R:
        status_code = 200
        text = '{"note": "quota info"}'

    assert client._is_quota_status(R()) is False


def test_quota_status_detects_429():
    class R:
        status_code = 429
        text = ""

    assert client._is_quota_status(R()) is True


def test_build_payload_with_and_without_image():
    p = client.build_payload("/tmp/x.png", "a cat", "Turbo")
    assert p["prompt"] == "a cat"
    assert p["mode"] == "Turbo"
    assert p["image"]["path"] == "/tmp/x.png"
    assert p["image"]["meta"] == {"_type": "gradio.FileData"}
    assert client.build_payload(None, "a cat", "Turbo")["image"] is None


def test_build_payload_has_space_fields():
    p = client.build_payload(None, "a cat", "Turbo")
    assert p["size"] == cfg.OMNI_SIZE
    assert p["negative_prompt"] == cfg.OMNI_NEGATIVE_PROMPT


def test_headers_use_x_hf_authorization():
    h = client._headers("hf_abc")
    assert h == {"X-HF-Authorization": "Bearer hf_abc"}
    assert "Authorization" not in h


def test_api_headers_use_authorization():
    assert client._api_headers("hf_abc") == {"Authorization": "Bearer hf_abc"}


def test_quota_sends_authorization_header(monkeypatch):
    seen = {}

    class R:
        status_code = 200

        def json(self):
            return {"current": 300, "base": 300}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        seen["headers"] = headers
        return R()

    monkeypatch.setattr(client.requests, "get", fake_get)
    info = client.quota("hf_abc")
    assert client.remaining_seconds(info) == 300
    assert seen["url"] == client.QUOTA_URL
    assert seen["headers"] == {"Authorization": "Bearer hf_abc"}


def test_parse_complete_list_and_dict():
    assert client.parse_complete([{"url": "https://x/a.png"}, "info"]) == "https://x/a.png"
    assert client.parse_complete({"path": "/file=b.png"}) == "/file=b.png"
    assert client.parse_complete([]) is None


# ——————————————— متن‌ها و دسترسی ———————————————
def test_template_args_parsing():
    assert C.parse_template_args("عنوان | a prompt") == ("عنوان", "a prompt")
    assert C.parse_template_args("no separator") is None
    assert C.parse_template_args(" | empty title") is None
    assert C.parse_template_args("title |   ") is None


def test_user_help_has_no_admin_content():
    text = C.help_for(False)
    assert "/tokens" not in text
    assert "/template_add" not in text
    assert "بخش مدیریت" not in text


def test_admin_help_includes_admin_section():
    assert "/template_add" in C.help_for(True)


def test_admin_commands_hidden_from_user_menu():
    user_cmds = {c for c, _ in C.USER_COMMANDS}
    assert not (user_cmds & C.ADMIN_ONLY_CMDS)


def test_every_line_is_rtl_marked():
    for line in C.USER_HELP.split("\n"):
        assert line.startswith(C.RLM)


def test_no_markdown_in_user_text():
    assert "**" not in C.USER_HELP and "`" not in C.USER_HELP


def test_store_file_is_json_v3():
    backend = MemoryBackend()
    TokenStore(backend=backend.pair()).add("hf_zzzz9999")
    doc = json.loads(backend.data)
    assert doc["v"] == 3 and "templates" in doc and "admins" in doc
    assert "hf_zzzz9999" not in backend.data  # توکن به‌صورت رمزنگاری‌شده ذخیره می‌شود
