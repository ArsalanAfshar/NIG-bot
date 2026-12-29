"""ریشه‌ی مخزن را به sys.path اضافه می‌کند تا تست‌ها از ریشه اجرا شوند.

با این تنظیم، دستور `python -m pytest tests -q` بسته‌ی `omni_bot` را از
ریشه‌ی مخزن پیدا می‌کند؛ حتی اگر تست‌ها خودشان مسیر را اضافه نکرده باشند.
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
