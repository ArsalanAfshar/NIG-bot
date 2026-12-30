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
import omni_bot.settings as S  # noqa: E402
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


def test_choose_token_falls_back_when_quota_read_fails():
    def broken_quota(token):
        raise RuntimeError("network down")

    idx, tok, rem = asyncio.run(choose_token(["hf_a", "hf_b"], 120, quota_fn=broken_quota))
    assert (idx, tok, rem) == (0, "hf_a", -1)


def test_choose_token_reports_no_quota_when_truly_exhausted():
    def low_quota(token):
        return {"current": 5}

    with pytest.raises(NoQuotaError):
        asyncio.run(choose_token(["hf_a", "hf_b"], 120, quota_fn=low_quota))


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
    text = C.help_for(True)
    assert "/settings" in text and "/tokens" in text and "/admin" in text
    assert C.help_for(True) != C.help_for(False)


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


# ——————————————— تنظیمات ساخت تصویر ———————————————
def test_settings_defaults_and_parse():
    assert S.normalize(None)["size"] == "auto"
    assert S.parse_setting("size", "2:3") == (True, "2:3")
    assert S.parse_setting("ratio", "16:9") == (True, "16:9")  # نام جایگزین
    assert S.parse_setting("size", "5:4")[0] is False
    assert S.parse_setting("steps", "12") == (True, "12")
    assert S.parse_setting("steps", "0")[0] is False
    assert S.parse_setting("steps", "51")[0] is False
    assert S.parse_setting("steps", "default") == (True, "default")
    assert S.parse_setting("cfg", "4.5") == (True, "4.5")
    assert S.parse_setting("cfg", "11")[0] is False
    assert S.parse_setting("negative", "deformed, blurry") == (True, "deformed, blurry")
    assert S.parse_setting("negative", "default") == (True, "default")
    assert S.parse_setting("seed", "random") == (True, "random")
    assert S.parse_setting("seed", "123") == (True, "123")
    assert S.parse_setting("seed", "-5")[0] is False
    assert S.parse_setting("nope", "x")[0] is False


def test_pick_closest_size():
    assert S.pick_closest_size(1.0) == "Square 1:1 (1024x1024)"
    assert S.pick_closest_size(3 / 4) == "Portrait 2:3 (768x1152)"      # عکس عمودی ۳:۴
    assert S.pick_closest_size(4 / 3) == "Landscape 3:2 (1152x768)"      # عکس افقی ۴:۳
    assert S.pick_closest_size(9 / 16) == "Portrait 9:16 (768x1344)"
    assert S.pick_closest_size(16 / 9) == "Landscape 16:9 (1344x768)"
    assert S.pick_closest_size(None) == "Square 1:1 (1024x1024)"


def test_resolve_size_auto_uses_input_image(tmp_path):
    from PIL import Image

    p = tmp_path / "portrait.jpg"
    Image.new("RGB", (768, 1152)).save(p)
    assert S.resolve_size("auto", str(p)) == "Portrait 2:3 (768x1152)"
    assert S.resolve_size("auto", None) == cfg.OMNI_SIZE
    assert S.resolve_size("16:9", str(p)) == "Landscape 16:9 (1344x768)"


def test_resolve_sends_mode_defaults_and_overrides(tmp_path):
    from PIL import Image

    p = tmp_path / "square.png"
    Image.new("RGB", (512, 512)).save(p)

    turbo = S.resolve({}, str(p), "turbo")
    assert turbo["size"] == "Square 1:1 (1024x1024)"
    assert turbo["steps"] == 8 and turbo["true_cfg_scale"] == 1.0

    quality = S.resolve({}, str(p), "quality")
    assert quality["steps"] == 35 and quality["true_cfg_scale"] == 5.0

    custom = S.resolve(
        {"size": "2:3", "steps": "12", "cfg": "4.5", "negative": "blurry", "seed": "777"},
        str(p), "quality",
    )
    assert custom["size"] == "Portrait 2:3 (768x1152)"
    assert custom["steps"] == 12
    assert custom["true_cfg_scale"] == 4.5
    assert custom["negative_prompt"] == "blurry"
    assert custom["seed"] == 777

    rnd = S.resolve({"seed": "random"}, str(p), "turbo")
    assert 0 <= rnd["seed"] <= S.MAX_SEED


def test_build_payload_applies_admin_params():
    params = {"size": "Portrait 2:3 (768x1152)", "steps": 12, "true_cfg_scale": 4.5, "seed": 7,
              "negative_prompt": "blurry"}
    p = client.build_payload(None, "a cat", "Quality - 35 steps (slower)", params)
    assert p["size"] == "Portrait 2:3 (768x1152)"
    assert p["steps"] == 12 and p["true_cfg_scale"] == 4.5 and p["seed"] == 7
    assert p["negative_prompt"] == "blurry"
    # بدون params، رفتار قبلی حفظ می‌شود
    old = client.build_payload(None, "a cat", "Turbo")
    assert old["size"] == cfg.OMNI_SIZE and "steps" not in old


def test_store_settings_round_trip():
    backend = MemoryBackend()
    s = TokenStore(backend=backend.pair())
    s.set_setting("size", "2:3")
    s.set_setting("steps", "12")
    again = TokenStore(backend=backend.pair())
    assert again.settings() == {"size": "2:3", "steps": "12"}
    assert again.clear_setting("steps") is True
    assert TokenStore(backend=backend.pair()).settings() == {"size": "2:3"}
    again.reset_settings()
    assert TokenStore(backend=backend.pair()).settings() == {}


def test_settings_commands_are_admin_only():
    assert "settings" in C.ADMIN_ONLY_CMDS
    assert "set" in C.ADMIN_ONLY_CMDS
    assert "reset_settings" in C.ADMIN_ONLY_CMDS
    text = C.help_for(False)
    assert "/set " not in text and "/settings" not in text


def test_parse_set_args():
    assert C.parse_set_args("size 2:3") == ("size", "2:3")
    assert C.parse_set_args("negative deformed, blurry") == ("negative", "deformed, blurry")
    assert C.parse_set_args("ratio 16:9") == ("size", "16:9")
    assert C.parse_set_args("steps") is None
    assert C.parse_set_args("bogus 1") is None


def test_settings_text_shows_values_rtl_marked():
    out = C.settings_text({"size": "2:3", "steps": "12", "cfg": "4.5", "seed": "777"})
    assert "۲:۳" in out and "12" in out and "4.5" in out and "777" in out
    for line in out.split("\n"):
        assert line.startswith(C.RLM)


# ——————————————— دکمه‌های شیشه‌ای و زنده‌بودن تغییرها ———————————————
def _all_buttons(rows):
    return [btn for row in rows for btn in row]


def test_keyboards_are_valid_and_short_enough():
    settings = {"size": "2:3", "steps": "12", "cfg": "4.5", "negative": "blurry", "seed": "777"}
    sets = [
        C.panel_rows(),
        C.settings_rows(settings),
        C.size_rows(settings),
        C.steps_rows(settings),
        C.cfg_rows(settings),
        C.negative_rows(settings),
        C.seed_rows(settings),
        C.status_rows(),
        C.admin_cancel_rows(),
        C.mode_rows(),
        C.template_rows([{"id": 1, "title": "انیمه", "prompt": "p"}]),
        C.templates_rows([{"id": 1, "title": "انیمه", "prompt": "p"}]),
        C.tokens_rows([{"id": 1, "mask": "…1234", "quota": "300s"}], 1),
    ]
    for rows in sets:
        buttons = _all_buttons(rows)
        assert buttons, rows
        for label, data in buttons:
            assert label.strip()
            assert data and len(data.encode("utf-8")) <= 64, data


def test_settings_main_rows_show_current_values():
    """صفحه‌ی اصلی تنظیمات فقط دکمه‌ی ورود به هر بخش است و مقدار فعلی روی آن نوشته شده."""
    rows = C.settings_rows({"size": "2:3", "steps": "12", "cfg": "4.5", "seed": "777"})
    labels = {data: label for label, data in _all_buttons(rows)}
    assert labels["sz"].endswith("۲:۳")
    assert labels["st"].endswith("12")
    assert labels["cf"].endswith("4.5")
    assert labels["sd"].endswith("777")
    assert "ng" in labels
    for code in ("sz:c:", "st:s:", "cf:s:"):
        assert not any(data.startswith(code) for data in labels)


def test_size_screen_marks_current_choice():
    labels = {data: label for label, data in _all_buttons(C.size_rows({"size": "2:3"}))}
    assert labels["sz:c:2:3"].startswith("✓")
    assert not labels["sz:c:1:1"].startswith("✓")
    assert "ast" in labels  # دکمه‌ی برگشت


def test_steps_screen_has_presets_manual_and_back():
    rows = C.steps_rows({"steps": "12"})
    labels = {data: label for label, data in _all_buttons(rows)}
    assert labels["st:s:12"].startswith("✓")
    assert labels["st:s:8"] == "8"
    for data in ("st:-", "st:+", "st:e", "st:d", "ast"):
        assert data in labels
    # هیچ برچسبی نباید بدون معنی باشد (مثل «➖ step» قدیمی)
    assert all(label.strip() for label in labels.values())


def test_cfg_screen_has_presets_manual_and_back():
    labels = {data: label for label, data in _all_buttons(C.cfg_rows({"cfg": "4.5"}))}
    assert labels["cf:s:5"] == "5"
    assert labels["cf:s:1"] == "1"
    assert "cf:e" in labels and "cf:d" in labels and "ast" in labels
    assert not any(label.startswith("✓") for label in labels.values())  # 4.5 بین پریست‌ها نیست


def test_negative_and_seed_screens():
    labels = {data: label for label, data in _all_buttons(
        C.negative_rows({"negative": "blurry"}))}
    assert "ng:e" in labels and "ng:d" in labels and "ast" in labels
    labels = {data: label for label, data in _all_buttons(C.seed_rows({"seed": "random"}))}
    assert labels["sd:r"].startswith("✓")
    assert not labels["sd:f"].startswith("✓")


def test_settings_section_texts_explain_terms():
    assert "CFG" in C.cfg_text({}) and "پرامپت" in C.cfg_text({})
    assert "Step" in C.steps_text({})
    for fn in (C.size_text, C.steps_text, C.cfg_text, C.negative_text, C.seed_text):
        text = fn({})
        assert "فعلی:" in text or "فعلی" in text
        for line in text.split("\n"):
            assert line.startswith(C.RLM), (fn.__name__, line)


def test_steps_and_cfg_stepper_buttons():
    assert S.next_steps("default", 1) == "12"
    assert S.next_steps("default", -1) == "6"
    assert S.next_steps("8", 1) == "12"
    assert S.next_steps("50", 1) == "50"
    assert S.next_steps("2", -1) == "2"
    assert S.next_cfg("default", 1) == "1.5"
    assert S.next_cfg("default", -1) == "1.0"
    assert S.next_cfg("10", 1) == "10.0"
    assert S.next_cfg("1", -1) == "1.0"


def test_templates_and_tokens_rows_have_delete_buttons():
    rows = C.templates_rows([{"id": 3, "title": "t", "prompt": "p"}])
    assert ("🗑 3", "tl:d:3") in _all_buttons(rows)
    assert ("➕ افزودن تمپلیت", "tl:a") in _all_buttons(rows)
    rows = C.tokens_rows([{"id": 1, "mask": "…aaaa", "quota": "300s"}], 1)
    assert ("🗑 1", "tk:d:0") in _all_buttons(rows)
    assert ("➕ افزودن توکن", "tk:a") in _all_buttons(rows)


def test_templates_text_escapes_html():
    out = C.templates_text([{"id": 1, "title": "<b>bad</b>", "prompt": "x & y"}])
    assert "<b>bad</b>" not in out
    assert "&lt;b&gt;bad&lt;/b&gt;" in out and "x &amp; y" in out


def test_new_token_is_live_immediately():
    backend = MemoryBackend()
    store = TokenStore(backend=backend.pair())
    assert store.plain_tokens() == []
    store.add("hf_live0001")
    assert store.plain_tokens() == ["hf_live0001"]
    assert backend.saves == 1
    # ذخیره‌ی بعدی هم دوباره فوری انجام می‌شود
    store.add("hf_live0002")
    assert store.plain_tokens() == ["hf_live0001", "hf_live0002"]


def test_add_many_saves_once_and_skips_duplicates():
    backend = MemoryBackend()
    store = TokenStore(backend=backend.pair())
    added, dup = store.add_many(["hf_a111", "hf_a111", "hf_b222"])
    assert (added, dup) == (2, 1)
    assert backend.saves == 1
    assert store.count() == 2


def test_failed_save_rolls_back_memory():
    class FailingBackend(MemoryBackend):
        def save(self, raw):
            raise StoreError("شبکه قطع است")

    backend = FailingBackend()
    store = TokenStore(backend=backend.pair())
    with pytest.raises(StoreError):
        store.add("hf_never0001")
    assert store.plain_tokens() == []
    with pytest.raises(StoreError):
        store.add_template("t", "p")
    assert store.templates() == []
    with pytest.raises(StoreError):
        store.set_setting("steps", "12")
    assert store.settings() == {}
    with pytest.raises(StoreError):
        store.add_admin(7)
    assert store.is_admin_id(7) is False


def test_reload_picks_up_external_change():
    backend = MemoryBackend()
    store = TokenStore(backend=backend.pair())
    store.add_template("اول", "p1")
    other = TokenStore(backend=backend.pair())
    other.add_template("دوم", "p2")
    assert len(store.templates()) == 1
    store.reload()
    assert [t["title"] for t in store.templates()] == ["اول", "دوم"]


def test_reload_failure_keeps_state():
    backend = MemoryBackend()
    store = TokenStore(backend=backend.pair())
    store.add("hf_keep0001")

    def failing():
        raise StoreError("شبکه قطع است")

    store._load_raw = failing  # شبیه‌سازی خطای خواندن
    with pytest.raises(StoreError):
        store.reload()
    assert store.plain_tokens() == ["hf_keep0001"]


# ——————————————— اعتبار HTML همه‌ی متن‌ها (parse_mode=HTML) ———————————————
_ALLOWED_TAGS = ("<b>", "</b>")


def _html_is_valid(text: str) -> bool:
    """متن باید فقط تگ‌های مجاز داشته باشد و < > & خام نداشته باشد."""
    rest = text
    for tag in _ALLOWED_TAGS:
        rest = rest.replace(tag, "")
    if "<" in rest or ">" in rest:
        return False
    # هر & باید بخشی از یک entity معتبر باشد
    import re

    return re.search(r"&(?!(lt|gt|amp|quot|#\d+);)", rest) is None


def test_every_command_text_is_valid_html():
    """تلگرام در parse_mode=HTML تگ ناشناخته (مثل <کلید>) را رد می‌کند و پیام ارسال نمی‌شود."""
    texts = {
        "USER_HELP": C.USER_HELP,
        "help_for(False)": C.help_for(False),
        "help_for(True)": C.help_for(True),
        "ADMIN_HELP": C.ADMIN_HELP,
        "SET_FORMAT": C.SET_FORMAT,
        "TEMPLATE_ADD_FORMAT": C.TEMPLATE_ADD_FORMAT,
        "ASK_ADMIN_STEPS": C.ASK_ADMIN_STEPS,
        "ASK_ADMIN_CFG": C.ASK_ADMIN_CFG,
        "size_screen": C.size_text({"size": "2:3"}),
        "steps_screen": C.steps_text({"steps": "12"}),
        "cfg_screen": C.cfg_text({"cfg": "4.5"}),
        "negative_screen": C.negative_text({"negative": "a < b & c"}),
        "seed_screen": C.seed_text({"seed": "random"}),
        "ASK_ADMIN_TOKENS": C.ASK_ADMIN_TOKENS,
        "ASK_ADMIN_TEMPLATE": C.ASK_ADMIN_TEMPLATE,
        "ASK_ADMIN_NEGATIVE": C.ASK_ADMIN_NEGATIVE,
        "ASK_ADMIN_SEED": C.ASK_ADMIN_SEED,
        "ADMIN_CANCEL_HINT": C.ADMIN_CANCEL_HINT,
        "ADMIN_INPUT_CANCELLED": C.ADMIN_INPUT_CANCELLED,
        "ADMIN_SET_DONE": C.ADMIN_SET_DONE,
        "ADMIN_OFF": C.ADMIN_OFF,
        "ADMIN_NEED_SECRET": C.ADMIN_NEED_SECRET,
        "ADMIN_BAD_SECRET": C.ADMIN_BAD_SECRET,
        "TOKEN_ADDED": C.TOKEN_ADDED,
        "TOKEN_DUPLICATE": C.TOKEN_DUPLICATE,
        "TOKEN_BAD_PREFIX": C.TOKEN_BAD_PREFIX,
        "TOKEN_DELETED": C.TOKEN_DELETED,
        "TOKEN_BAD": C.TOKEN_BAD,
        "TEMPLATE_DELETED": C.TEMPLATE_DELETED,
        "TEMPLATE_BAD": C.TEMPLATE_BAD,
        "SETTINGS_RESET": C.SETTINGS_RESET,
        "PHOTO_READY": C.PHOTO_READY,
        "PHOTO_NO_TEMPLATES": C.PHOTO_NO_TEMPLATES,
        "ASK_PROMPT": C.ASK_PROMPT,
        "ASK_MODE": C.ASK_MODE,
        "STATUS_GENERATING": C.STATUS_GENERATING,
        "RESULT_CAPTION": C.RESULT_CAPTION,
        "ERR_GENERIC": C.ERR_GENERIC,
        "ERR_NO_QUOTA": C.ERR_NO_QUOTA,
        "ERR_NO_TOKENS": C.ERR_NO_TOKENS,
        "ERR_DOWNLOAD": C.ERR_DOWNLOAD,
        "NEED_IMAGE": C.NEED_IMAGE,
        "NEED_IMAGE_AGAIN": C.NEED_IMAGE_AGAIN,
        "PROMPT_EMPTY": C.PROMPT_EMPTY,
        "STALE_TEMPLATE": C.STALE_TEMPLATE,
        "START_WITH_IMAGE": C.START_WITH_IMAGE,
        "panel": C.panel_text(2, 3, {"size": "2:3", "steps": "12"}),
        "settings": C.settings_text({"size": "2:3", "steps": "12", "cfg": "4.5",
                                     "negative": "blurry", "seed": "777"}),
        "status": C.status_text(2, 3, {}, 120, "https://x.hf.space"),
        "tokens": C.tokens_text([{"id": 1, "mask": "…1234", "quota": "300s"}], 1),
        "tokens_empty": C.tokens_text([], 0),
        "templates": C.templates_text([{"id": 1, "title": "t", "prompt": "p"}]),
        "templates_empty": C.templates_text([]),
    }
    bad = [name for name, text in texts.items() if not _html_is_valid(text)]
    assert not bad, bad


def test_angle_brackets_are_escaped_not_raw():
    # جای‌نگهدارهای دستور باید entity باشند تا تلگرام پیام را رد نکند
    assert "&lt; کلید&gt;" not in C.ADMIN_HELP
    assert "&lt;کلید&gt;" in C.ADMIN_HELP
    assert "&lt;رمز&gt;" in C.ADMIN_NEED_SECRET
    assert "&lt;کلید&gt;" in C.SET_FORMAT


def test_help_text_with_title_containing_html_is_escaped():
    out = C.templates_text([{"id": 1, "title": "<کلید>", "prompt": "a < b & c"}])
    assert _html_is_valid(out)


def test_all_user_texts_are_rtl_and_html_free():
    for name in ("USER_HELP", "PHOTO_READY", "PHOTO_NO_TEMPLATES", "ASK_PROMPT", "ASK_MODE",
                 "STATUS_GENERATING", "RESULT_CAPTION", "ERR_GENERIC", "ERR_NO_QUOTA",
                 "NEED_IMAGE", "STALE_TEMPLATE", "START_WITH_IMAGE"):
        text = getattr(C, name)
        assert text, name
        for line in text.split("\n"):
            assert line.startswith(C.RLM), (name, line)
        assert "**" not in text and "`" not in text, name


def test_admin_callback_detection():
    import omni_bot.bot as B

    for data in ("ap", "ast", "as", "tk", "tl", "sz", "sz:c:2:3", "st", "st:s:12",
                 "st:+", "st:-", "st:e", "st:d", "cf", "cf:s:4.5", "cf:+", "cf:-",
                 "cf:e", "cf:d", "ng", "ng:e", "ng:d", "sd", "sd:r", "sd:f",
                 "sr", "xx", "tk:d:0", "tl:d:2", "tk:a", "tl:a"):
        assert B.is_admin_callback(data), data
    for data in ("tpl:1", "custom", "mode:turbo", "mode:quality", ""):
        assert not B.is_admin_callback(data), data


def test_manual_number_entry_for_steps_and_cfg():
    """ورودی دستی: هر عدد معتبر در محدوده باید پذیرفته و ذخیره شود."""
    assert S.parse_setting("steps", "17") == (True, "17")
    assert S.parse_setting("cfg", "3.75") == (True, "3.75")
    assert S.parse_setting("cfg", "2") == (True, "2.0")
    assert S.parse_setting("steps", "51")[0] is False
    assert S.parse_setting("cfg", "10.5")[0] is False
    assert S.parse_setting("steps", "abc")[0] is False


def test_admin_input_prompts_are_valid_html_and_rtl():
    for name in ("ASK_ADMIN_STEPS", "ASK_ADMIN_CFG", "ASK_ADMIN_NEGATIVE", "ASK_ADMIN_SEED"):
        text = getattr(C, name)
        assert "عدد" in text or "بنویس" in text or "بفرست" in text
        for line in text.split("\n"):
            assert line.startswith(C.RLM)
        assert _html_is_valid(text), name


def test_store_reload_is_serialized_with_writes():
    backend = MemoryBackend()
    store = TokenStore(backend=backend.pair())
    with store.locked():
        store.add("hf_locked001")   # reentrant: نباید قفل کند
    assert store.count() == 1
