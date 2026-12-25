"""Windows that are never looked at, and ones not worth a word."""

from __future__ import annotations

import re

_SENSITIVE = re.compile(
    r"password|passwort|1password|bitwarden|keepass|lastpass|dashlane|credential|log ?in|"
    r"sign ?in|bank|wallet|checkout|payment|paypal|incognito|private (window|browsing)|"
    r"đăng nhập|mật khẩu|ngân hàng|thanh toán|ẩn danh|inprivate|\.env\b|token|secret", re.IGNORECASE)
IGNORE = {"", "explorer.exe", "pythonw.exe", "python.exe", "lockapp.exe", "searchhost.exe",
           "shellexperiencehost.exe", "startmenuexperiencehost.exe", "consent.exe"}


def sensitive(app: str, title: str) -> bool:
    return bool(_SENSITIVE.search(f"{app} {title}"))
