"""Fetcher YouTube untuk channel @kantahkotatangsel (prioritas YouTube Data API v3 resmi)."""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

import yt_dlp

from app.config import ACCOUNTS, YOUTUBE_CHANNEL_ID, YOUTUBE_UPLOADS_PLAYLIST_ID
from app.fetchers.base import (
    PostItem,
    is_in_month,
    make_post_id,
    parse_compact_number,
    suggest_kriteria,
    suggest_substansi,
)

WIB_TZ = timezone(timedelta(hours=7))


def _iso_to_wib_date(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(WIB_TZ).strftime("%Y-%m-%d")
    except Exception:
        return iso_str[:10]


def _iso_to_wib_ts(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone(WIB_TZ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return iso_str[:19]


def _yt_api_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    import urllib.error

    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("YOUTUBE_API_KEY belum tersedia.")
    url = f"https://www.googleapis.com/youtube/v3/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"X-Goog-Api-Key": api_key})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"YouTube API HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal terhubung ke YouTube API: {exc.reason}") from None


def _extract_yt_video_id(url: str) -> str | None:
    patterns = [
        r"[?&]v=([A-Za-z0-9_-]{6,32})",
        r"youtu\.be/([A-Za-z0-9_-]{6,32})",
        r"youtube\.com/shorts/([A-Za-z0-9_-]{6,32})",
    ]
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return None


def _fetch_youtube_single_api(url: str) -> PostItem:
    vid = _extract_yt_video_id(url)
    if not vid:
        raise RuntimeError("ID video YouTube tidak ditemukan pada URL.")
    data = _yt_api_get("videos", {"part": "snippet,statistics", "id": vid})
    items = data.get("items") or []
    if not items:
        raise RuntimeError("Video YouTube tidak ditemukan melalui YouTube API.")
    v = items[0]
    snip = v.get("snippet") or {}
    stats = v.get("statistics") or {}
    title = snip.get("title") or ""
    desc = snip.get("description") or ""
    pub = _iso_to_wib_date(snip.get("publishedAt") or "")
    canonical = f"https://www.youtube.com/watch?v={vid}"
    thumbs = snip.get("thumbnails") or {}
    thumb_url = (thumbs.get("medium") or thumbs.get("default") or {}).get("url") or f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
    full_text = f"{title}\n{desc}".strip() if desc else title
    return PostItem(
        id=make_post_id("youtube", canonical),
        platform="youtube",
        url=canonical,
        published_at=pub,
        title_or_caption=full_text,
        thumbnail=thumb_url,
        views=int(stats.get("viewCount") or 0),
        likes=int(stats.get("likeCount") or 0),
        comments=int(stats.get("commentCount") or 0),
        kriteria=suggest_kriteria("youtube", full_text),
        substansi=suggest_substansi(title),
        source="auto",
    )


def _fetch_youtube_month_api(year: int, month: int) -> tuple[list[PostItem], int]:
    ch_data = _yt_api_get("channels", {"part": "statistics", "id": YOUTUBE_CHANNEL_ID})
    ch_items = ch_data.get("items") or []
    followers = int(ch_items[0]["statistics"].get("subscriberCount") or 0) if ch_items else 0

    target_start = f"{year:04d}-{month:02d}-01"
    video_ids: list[str] = []
    page_token: str | None = None

    for _ in range(8):
        params: dict[str, Any] = {
            "part": "snippet,contentDetails",
            "playlistId": YOUTUBE_UPLOADS_PLAYLIST_ID,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token
        pl = _yt_api_get("playlistItems", params)
        items = pl.get("items") or []
        if not items:
            break

        older_streak = 0
        for it in items:
            snip = it.get("snippet") or {}
            cd = it.get("contentDetails") or {}
            vid = cd.get("videoId") or (snip.get("resourceId") or {}).get("videoId")
            pub_raw = cd.get("videoPublishedAt") or snip.get("publishedAt") or ""
            pub_date = _iso_to_wib_date(pub_raw)
            if not vid or not pub_date:
                continue
            if is_in_month(pub_date, year, month):
                video_ids.append(vid)
                older_streak = 0
            elif pub_date < target_start:
                older_streak += 1

        page_token = pl.get("nextPageToken")
        if not page_token or older_streak >= 10:
            break

    # Deduplicate keeping order
    unique_ids = list(dict.fromkeys(video_ids))
    results: list[PostItem] = []

    for i in range(0, len(unique_ids), 50):
        chunk = unique_ids[i : i + 50]
        v_data = _yt_api_get("videos", {"part": "snippet,statistics", "id": ",".join(chunk)})
        for v in v_data.get("items") or []:
            vid = v["id"]
            snip = v.get("snippet") or {}
            stats = v.get("statistics") or {}
            pub_date = _iso_to_wib_date(snip.get("publishedAt") or "")
            if not is_in_month(pub_date, year, month):
                continue
            title = snip.get("title") or ""
            desc = snip.get("description") or ""
            canonical = f"https://www.youtube.com/watch?v={vid}"
            thumbs = snip.get("thumbnails") or {}
            thumb_url = (thumbs.get("medium") or thumbs.get("default") or {}).get("url") or f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
            full_text = f"{title}\n{desc}".strip() if desc else title
            results.append(
                PostItem(
                    id=make_post_id("youtube", canonical),
                    platform="youtube",
                    url=canonical,
                    published_at=pub_date,
                    published_ts=_iso_to_wib_ts(snip.get("publishedAt") or ""),
                    title_or_caption=full_text,
                    thumbnail=thumb_url,
                    views=int(stats.get("viewCount") or 0),
                    likes=int(stats.get("likeCount") or 0),
                    comments=int(stats.get("commentCount") or 0),
                    kriteria=suggest_kriteria("youtube", full_text),
                    substansi=suggest_substansi(title),
                    source="auto",
                )
            )

    return results, followers


def _fetch_yt_comment_count_fallback(url: str) -> int:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        m = re.search(r'"commentCount"\s*:\s*\{\s*"simpleText"\s*:\s*"([^"]+)"', html)
        if m:
            return parse_compact_number(m.group(1))
        m2 = re.search(r'"commentCount"\s*:\s*"(\d+)"', html)
        if m2:
            return int(m2.group(1))
    except Exception:
        pass
    return 0


def _format_upload_date(upload_date: str | None, timestamp: int | None) -> str:
    if upload_date and len(upload_date) == 8:
        return f"{upload_date[0:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
    if timestamp:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")
    return ""


def fetch_youtube_single(url: str) -> PostItem:
    """Ambil metrik satu video/shorts YouTube (prioritas YouTube Data API v3)."""
    if os.environ.get("YOUTUBE_API_KEY"):
        try:
            return _fetch_youtube_single_api(url)
        except Exception:
            pass

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "js_runtimes": {"node": {}},
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    pub = _format_upload_date(info.get("upload_date"), info.get("timestamp"))
    title = info.get("title") or ""
    desc = info.get("description") or ""
    views = int(info.get("view_count") or 0)
    likes = int(info.get("like_count") or 0)
    comments = info.get("comment_count")
    if comments is None:
        comments = _fetch_yt_comment_count_fallback(url)
    comments = int(comments or 0)
    canonical = info.get("webpage_url") or url

    return PostItem(
        id=make_post_id("youtube", canonical),
        platform="youtube",
        url=canonical,
        published_at=pub,
        title_or_caption=title,
        views=views,
        likes=likes,
        comments=comments,
        kriteria=suggest_kriteria("youtube", f"{title}\n{desc}"),
        substansi=suggest_substansi(title),
        source="auto",
    )


def fetch_youtube_month(year: int, month: int, max_per_tab: int = 40) -> tuple[list[PostItem], int]:
    """Tarik video & shorts YouTube Kantah Tangsel pada bulan tertentu (API resmi -> fallback yt-dlp)."""
    if os.environ.get("YOUTUBE_API_KEY"):
        return _fetch_youtube_month_api(year, month)

    base_url = ACCOUNTS["youtube"]["url"].rstrip("/")
    tabs = [f"{base_url}/videos", f"{base_url}/shorts"]

    flat_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "playlistend": max_per_tab,
    }
    detail_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "js_runtimes": {"node": {}},
    }

    followers = 0
    seen_ids: set[str] = set()
    candidates: list[dict[str, Any]] = []

    with yt_dlp.YoutubeDL(flat_opts) as ydl:
        for tab_url in tabs:
            try:
                res = ydl.extract_info(tab_url, download=False)
            except Exception:
                continue
            if not followers and res.get("channel_follower_count"):
                followers = int(res["channel_follower_count"])
            for entry in res.get("entries") or []:
                vid = entry.get("id")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                candidates.append(entry)

    target_prefix = f"{year:04d}-{month:02d}-01"
    results: list[PostItem] = []

    with yt_dlp.YoutubeDL(detail_opts) as ydl:
        consecutive_older = 0
        for entry in candidates:
            entry_url = entry.get("url") or f"https://www.youtube.com/watch?v={entry['id']}"
            try:
                info = ydl.extract_info(entry_url, download=False)
            except Exception:
                continue
            pub = _format_upload_date(info.get("upload_date"), info.get("timestamp"))
            if not pub:
                continue

            if is_in_month(pub, year, month):
                consecutive_older = 0
                title = info.get("title") or entry.get("title") or ""
                desc = info.get("description") or ""
                views = int(info.get("view_count") or entry.get("view_count") or 0)
                likes = int(info.get("like_count") or 0)
                comments = info.get("comment_count")
                if comments is None:
                    comments = _fetch_yt_comment_count_fallback(entry_url)
                comments = int(comments or 0)
                canonical = entry_url if "/shorts/" in entry_url else (info.get("webpage_url") or entry_url)

                results.append(
                    PostItem(
                        id=make_post_id("youtube", canonical),
                        platform="youtube",
                        url=canonical,
                        published_at=pub,
                        title_or_caption=title,
                        views=views,
                        likes=likes,
                        comments=comments,
                        kriteria=suggest_kriteria("youtube", f"{title}\n{desc}"),
                        substansi=suggest_substansi(title),
                        source="auto",
                    )
                )
            elif pub < target_prefix:
                consecutive_older += 1
                if consecutive_older >= 12:
                    break

    return results, followers
