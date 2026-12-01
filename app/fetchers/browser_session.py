"""Manajemen profil browser persisten (Chrome/Edge) untuk login IG, FB, dan X."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Playwright, sync_playwright

from app.config import ACCOUNTS, BROWSER_PROFILE_DIR

_BROWSER_LOCK = threading.Lock()
_LOGIN_THREAD: threading.Thread | None = None
_LOGIN_ACTIVE = False


def detect_browser_channel() -> str:
    """Pilih Chrome jika tersedia, atau Microsoft Edge."""
    chrome_paths = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for p in chrome_paths:
        if p.exists():
            return "chrome"
    return "msedge"


def launch_persistent(p: Playwright, headless: bool = True) -> BrowserContext:
    """Buka persistent context menggunakan profil lokal di workspace."""
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    channel = detect_browser_channel()
    return p.chromium.launch_persistent_context(
        user_data_dir=str(BROWSER_PROFILE_DIR),
        channel=channel,
        headless=headless,
        viewport={"width": 1280, "height": 860},
        locale="id-ID",
        args=["--disable-blink-features=AutomationControlled"],
    )


def is_login_browser_open() -> bool:
    return _LOGIN_ACTIVE


def open_login_window(platform: str | None = None) -> dict[str, Any]:
    """Buka jendela browser nyata agar user bisa login IG/FB/X satu kali."""
    global _LOGIN_THREAD, _LOGIN_ACTIVE
    if _LOGIN_ACTIVE:
        return {"ok": True, "already_open": True, "message": "Jendela browser login sudah terbuka. Silakan login lalu tutup jendela browser tersebut jika sudah selesai."}

    if not _BROWSER_LOCK.acquire(blocking=False):
        return {"ok": False, "message": "Browser sedang dipakai proses tarik data. Tunggu sebentar lalu coba lagi."}

    def _runner() -> None:
        global _LOGIN_ACTIVE
        _LOGIN_ACTIVE = True
        try:
            with sync_playwright() as p:
                ctx = launch_persistent(p, headless=False)
                urls = (
                    [ACCOUNTS[platform]["url"]]
                    if platform and platform in ACCOUNTS
                    else ["https://x.com/i/flow/login"]
                )
                first_page = ctx.pages[0] if ctx.pages else ctx.new_page()
                first_page.goto(urls[0], wait_until="domcontentloaded")
                for u in urls[1:]:
                    pg = ctx.new_page()
                    pg.goto(u, wait_until="domcontentloaded")
                closed = threading.Event()
                ctx.on("close", lambda *_: closed.set())
                # Tunggu hingga semua halaman / browser ditutup oleh user
                while not closed.is_set() and len(ctx.pages) > 0:
                    try:
                        ctx.pages[0].wait_for_timeout(500)
                    except Exception:
                        break
                try:
                    if not closed.is_set():
                        ctx.close()
                except Exception:
                    pass
        finally:
            _LOGIN_ACTIVE = False
            _BROWSER_LOCK.release()

    _LOGIN_THREAD = threading.Thread(target=_runner, daemon=True)
    _LOGIN_THREAD.start()
    return {
        "ok": True,
        "already_open": False,
        "message": "Jendela browser X dibuka. Silakan login memakai akun viewer/cadangan X, lalu tutup jendela browser jika sudah selesai.",
    }


def get_browser_lock() -> threading.Lock:
    return _BROWSER_LOCK


def check_login_status() -> dict[str, Any]:
    """Cek apakah folder profil browser dan cookies untuk IG/FB/X sudah ada."""
    cookies_db = BROWSER_PROFILE_DIR / "Default" / "Network" / "Cookies"
    alt_cookies = BROWSER_PROFILE_DIR / "Default" / "Cookies"
    has_profile = BROWSER_PROFILE_DIR.exists() and (cookies_db.exists() or alt_cookies.exists())
    return {
        "profile_exists": has_profile,
        "login_window_open": _LOGIN_ACTIVE,
        "browser_channel": detect_browser_channel(),
    }
