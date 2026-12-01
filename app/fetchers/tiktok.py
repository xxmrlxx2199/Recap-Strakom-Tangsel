"""Fetcher TikTok untuk akun @kantahtangsel (guest browser item_list + fallback yt-dlp)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import yt_dlp
from playwright.sync_api import sync_playwright

from app.config import ACCOUNTS
from app.fetchers.base import (
    PostItem,
    is_in_month,
    make_post_id,
    suggest_kriteria,
    suggest_substansi,
)
from app.fetchers.browser_session import detect_browser_channel

WIB_TZ = timezone(timedelta(hours=7))


def _format_ts(upload_date: str | None, timestamp: int | None) -> str:
    if timestamp:
        return datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone(WIB_TZ).strftime("%Y-%m-%d %H:%M:%S")
    if upload_date and len(upload_date) == 8:
        return f"{upload_date[0:4]}-{upload_date[4:6]}-{upload_date[6:8]} 00:00:00"
    return ""


def _format_date(upload_date: str | None, timestamp: int | None) -> str:
    if timestamp:
        return datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone(WIB_TZ).strftime("%Y-%m-%d")
    if upload_date and len(upload_date) == 8:
        return f"{upload_date[0:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
    return ""


def fetch_tiktok_single(url: str) -> PostItem:
    """Ambil metrik satu video/foto TikTok dari URL."""
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignore_no_formats_error": True,
        "ignoreerrors": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}

    pub = _format_date(info.get("upload_date"), info.get("timestamp"))
    title = info.get("title") or info.get("description") or ""
    canonical = info.get("webpage_url") or url
    thumb_url = info.get("thumbnail") or ""
    if not thumb_url and info.get("thumbnails"):
        thumb_url = (info["thumbnails"][-1] or {}).get("url") or ""

    return PostItem(
        id=make_post_id("tiktok", canonical),
        platform="tiktok",
        url=canonical,
        published_at=pub,
        published_ts=_format_ts(info.get("upload_date"), info.get("timestamp")),
        title_or_caption=title,
        thumbnail=thumb_url,
        views=int(info.get("view_count") or 0),
        likes=int(info.get("like_count") or 0),
        comments=int(info.get("comment_count") or 0),
        kriteria=suggest_kriteria("tiktok", title),
        substansi=suggest_substansi(title),
        source="auto",
    )


def _fetch_tiktok_month_guest_browser(year: int, month: int, max_scrolls: int = 12) -> tuple[list[PostItem], int]:
    """Ambil postingan video & foto TikTok via guest browser (tanpa login) dari API item_list."""
    profile_url = ACCOUNTS["tiktok"]["url"]
    items_by_id: dict[str, dict[str, Any]] = {}
    followers = 0
    target_start = f"{year:04d}-{month:02d}-01"

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel=detect_browser_channel(),
            headless=False,
            args=["--disable-blink-features=AutomationControlled", "--window-position=-2000,-2000"],
        )
        ctx = browser.new_context(viewport={"width": 1280, "height": 860}, locale="id-ID")
        try:
            pg = ctx.new_page()

            def on_resp(resp: Any) -> None:
                nonlocal followers
                if "/api/post/item_list" not in resp.url:
                    return
                try:
                    data = resp.json()
                except Exception:
                    return
                for it in data.get("itemList") or []:
                    vid = str(it.get("id") or "")
                    if not vid:
                        continue
                    items_by_id[vid] = it
                    astats = it.get("authorStats") or {}
                    if not followers and astats.get("followerCount"):
                        followers = int(astats["followerCount"])

            pg.on("response", on_resp)
            pg.goto(profile_url, wait_until="domcontentloaded", timeout=25000)
            pg.wait_for_timeout(4500)

            for _ in range(max_scrolls):
                # Cek apakah sudah cukup melewati awal bulan target
                older_count = 0
                for it in items_by_id.values():
                    ct = it.get("createTime")
                    if ct:
                        d_str = _format_date(None, int(ct))
                        if d_str and d_str < target_start:
                            older_count += 1
                if older_count >= 10:
                    break
                pg.mouse.wheel(0, 2400)
                pg.wait_for_timeout(1600)
        finally:
            browser.close()

    results: list[PostItem] = []
    for vid, it in items_by_id.items():
        ct = it.get("createTime")
        if not ct:
            continue
        ts_int = int(ct)
        pub = _format_date(None, ts_int)
        if not pub or not is_in_month(pub, year, month):
            continue

        canonical = f"https://www.tiktok.com/@kantahtangsel/video/{vid}"
        caption = it.get("desc") or ""
        stats = it.get("stats") or {}
        thumb = (it.get("video") or {}).get("cover") or ""
        if not thumb:
            img_cover = ((it.get("imagePost") or {}).get("cover") or {}).get("imageURL") or {}
            urls = img_cover.get("urlList") or []
            if urls:
                thumb = urls[0]

        results.append(
            PostItem(
                id=make_post_id("tiktok", canonical),
                platform="tiktok",
                url=canonical,
                published_at=pub,
                published_ts=_format_ts(None, ts_int),
                title_or_caption=caption,
                thumbnail=thumb,
                views=int(stats.get("playCount") or 0),
                likes=int(stats.get("diggCount") or 0),
                comments=int(stats.get("commentCount") or 0),
                kriteria=suggest_kriteria("tiktok", caption),
                substansi=suggest_substansi(caption),
                source="auto",
            )
        )

    return results, followers


def fetch_tiktok_month(year: int, month: int, max_items: int = 120) -> tuple[list[PostItem], int]:
    """Tarik video & foto TikTok Kantah Tangsel pada bulan tertentu."""
    try:
        items, followers = _fetch_tiktok_month_guest_browser(year, month)
        if items:
            return items, followers
    except Exception:
        pass

    profile_url = ACCOUNTS["tiktok"]["url"]
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignore_no_formats_error": True,
        "ignoreerrors": True,
        "playlistend": max_items,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        res = ydl.extract_info(profile_url, download=False) or {}

    entries = res.get("entries") or []
    followers = int(res.get("channel_follower_count") or 0)
    results: list[PostItem] = []

    for info in entries:
        if not info:
            continue
        pub = _format_date(info.get("upload_date"), info.get("timestamp"))
        if not pub or not is_in_month(pub, year, month):
            continue

        canonical = info.get("webpage_url") or info.get("url") or ""
        if not canonical:
            continue
        title = info.get("title") or info.get("description") or ""
        thumb_url = info.get("thumbnail") or ""
        if not thumb_url and info.get("thumbnails"):
            thumb_url = (info["thumbnails"][-1] or {}).get("url") or ""

        results.append(
            PostItem(
                id=make_post_id("tiktok", canonical),
                platform="tiktok",
                url=canonical,
                published_at=pub,
                published_ts=_format_ts(info.get("upload_date"), info.get("timestamp")),
                title_or_caption=title,
                thumbnail=thumb_url,
                views=int(info.get("view_count") or 0),
                likes=int(info.get("like_count") or 0),
                comments=int(info.get("comment_count") or 0),
                kriteria=suggest_kriteria("tiktok", title),
                substansi=suggest_substansi(title),
                source="auto",
            )
        )

    return results, followers
