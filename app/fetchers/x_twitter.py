"""Fetcher X / Twitter untuk akun @KantahTangsel via Playwright + oEmbed fallback."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from playwright.sync_api import sync_playwright

from app.config import ACCOUNTS
from app.fetchers.base import (
    PostItem,
    is_in_month,
    make_post_id,
    parse_compact_number,
    suggest_kriteria,
    suggest_substansi,
)
from app.fetchers.browser_session import get_browser_lock, is_login_browser_open, launch_persistent

WIB_TZ = timezone(timedelta(hours=7))
_TWITTER_EPOCH_MS = 1288834974657


def _ts_from_status_url(url: str) -> str:
    """Hitung timestamp WIB (YYYY-MM-DD HH:MM:SS) dari Twitter Snowflake status ID."""
    m = re.search(r"/status/(\d+)", url)
    if not m:
        return ""
    try:
        sid = int(m.group(1))
        ts_ms = (sid >> 22) + _TWITTER_EPOCH_MS
        return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone(WIB_TZ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _date_from_status_url(url: str) -> str:
    """Hitung tanggal WIB (YYYY-MM-DD) dari Twitter Snowflake status ID."""
    ts = _ts_from_status_url(url)
    return ts[:10] if ts else ""


def _walk_x_tweets(obj: Any, collected: dict[str, dict[str, Any]]) -> None:
    """Rekursif ekstrak tweet dari payload GraphQL UserTweets X/Twitter."""
    if isinstance(obj, dict):
        legacy = obj.get("legacy")
        rest_id = obj.get("rest_id")
        if isinstance(legacy, dict) and rest_id and "full_text" in legacy and "created_at" in legacy:
            created_raw = legacy.get("created_at", "")
            pub = ""
            try:
                dt = datetime.strptime(created_raw, "%a %b %d %H:%M:%S %z %Y")
                pub = dt.astimezone(WIB_TZ).strftime("%Y-%m-%d")
            except Exception:
                pass
            views = parse_compact_number((obj.get("views") or {}).get("count"))
            likes = int(legacy.get("favorite_count") or 0)
            comments = int(legacy.get("reply_count") or 0)
            text = legacy.get("full_text") or ""
            media_list = (legacy.get("entities") or {}).get("media") or []
            thumb_url = media_list[0].get("media_url_https") or "" if media_list else ""
            url = f"https://x.com/KantahTangsel/status/{rest_id}"
            if pub:
                collected[str(rest_id)] = {
                    "url": url,
                    "published_at": pub,
                    "caption": text,
                    "thumbnail": thumb_url,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                }
        for v in obj.values():
            _walk_x_tweets(v, collected)
    elif isinstance(obj, list):
        for item in obj:
            _walk_x_tweets(item, collected)


def _fetch_x_oembed(url: str) -> dict[str, str] | None:
    """Ambil teks tweet publik via oEmbed resmi X tanpa login."""
    try:
        api = f"https://publish.twitter.com/oembed?omit_script=1&url={urllib.parse.quote(url, safe='')}"
        with urllib.request.urlopen(api, timeout=8) as r:
            d = json.loads(r.read().decode("utf-8"))
        raw_html = d.get("html") or ""
        text = re.sub(r"<[^>]+>", " ", raw_html)
        text = re.sub(r"\s+", " ", text).strip()
        return {"text": text}
    except Exception:
        return None


_EXTRACT_ARTICLES_JS = """() => {
    const out = [];
    for (const art of document.querySelectorAll('article')) {
        const statusAnchor = art.querySelector('a[href*="/status/"]');
        if (!statusAnchor) continue;
        const cleanUrl = statusAnchor.href.split('?')[0].replace(/\\/analytics$/, '');
        if (!/\\/status\\/\\d+$/.test(cleanUrl)) continue;

        let likes = '0';
        let reply = '0';
        for (const el of art.querySelectorAll('button[aria-label], a[aria-label]')) {
            const aria = el.getAttribute('aria-label') || '';
            if (/\\bLike\\b/i.test(aria)) likes = aria;
            if (/\\bRepl/i.test(aria)) reply = aria;
        }
        const viewsEl = art.querySelector('a[href*="/analytics"]');
        const views = viewsEl ? (viewsEl.innerText || viewsEl.getAttribute('aria-label') || '0') : '0';

        const tweetTextEl = art.querySelector('[data-testid="tweetText"]');
        let txt = tweetTextEl ? tweetTextEl.innerText : '';
        if (!txt) {
            const lines = (art.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
            // Lewati nama akun, @handle, dan timestamp singkat di 3 baris awal
            const bodyLines = lines.filter((l, idx) => {
                if (idx <= 2 && (l.startsWith('@') || /^\\d+[smhd]$/.test(l) || /Kantor Pertanahan/i.test(l))) return false;
                if (/^\\d{2}:\\d{2}$/.test(l) || l === views.trim()) return false;
                return true;
            });
            txt = bodyLines.join(' ');
        }

        const thumbEl = art.querySelector('img[src*="pbs.twimg.com/media"], img[src*="video_thumb"], video[poster]');
        const thumb = thumbEl ? (thumbEl.getAttribute('src') || thumbEl.getAttribute('poster') || '') : '';

        out.push({ url: cleanUrl, txt, thumb, reply, like: likes, views });
    }
    return out;
}"""


def _parse_aria_count(raw: str) -> int:
    if not raw:
        return 0
    m = re.search(r"([\d.,]+\s*[kKmM]?)", raw)
    return parse_compact_number(m.group(1)) if m else 0


def fetch_x_single(url: str) -> PostItem:
    """Ambil metrik satu postingan X/Twitter (Playwright non-headless atau oEmbed)."""
    if is_login_browser_open():
        oembed = _fetch_x_oembed(url)
        if oembed:
            return PostItem(
                id=make_post_id("x", url),
                platform="x",
                url=url,
                published_at=_date_from_status_url(url) or datetime.now().strftime("%Y-%m-%d"),
                title_or_caption=oembed["text"],
                views=0,
                likes=0,
                comments=0,
                kriteria=suggest_kriteria("x", oembed["text"]),
                substansi=suggest_substansi(oembed["text"]),
                source="manual",
                needs_review=True,
                note="Teks diambil via oEmbed (tanpa login); lengkapi views/likes/komen di Meja Kurasi.",
            )
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")

    captured: dict[str, dict[str, Any]] = {}
    dom_list: list[dict[str, str]] = []
    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=False)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()

                def on_resp(resp: Any) -> None:
                    if "/graphql/" in resp.url:
                        try:
                            _walk_x_tweets(resp.json(), captured)
                        except Exception:
                            pass

                page.on("response", on_resp)
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                try:
                    page.wait_for_selector('article a[href*="/status/"]', timeout=12000)
                except Exception:
                    pass
                page.wait_for_timeout(1500)
                dom_list = page.evaluate(_EXTRACT_ARTICLES_JS)
            finally:
                ctx.close()

    m_id = re.search(r"/status/(\d+)", url)
    tid = m_id.group(1) if m_id else ""
    if tid and tid in captured:
        c = captured[tid]
        return PostItem(
            id=make_post_id("x", c["url"]),
            platform="x",
            url=c["url"],
            published_at=c["published_at"],
            title_or_caption=c["caption"],
            views=c["views"],
            likes=c["likes"],
            comments=c["comments"],
            kriteria=suggest_kriteria("x", c["caption"]),
            substansi=suggest_substansi(c["caption"]),
            source="auto",
        )

    if dom_list:
        d = dom_list[0]
        return PostItem(
            id=make_post_id("x", url),
            platform="x",
            url=url,
            published_at=_date_from_status_url(url) or datetime.now().strftime("%Y-%m-%d"),
            title_or_caption=d["txt"],
            views=_parse_aria_count(d["views"]),
            likes=_parse_aria_count(d["like"]),
            comments=_parse_aria_count(d["reply"]),
            kriteria=suggest_kriteria("x", d["txt"]),
            substansi=suggest_substansi(d["txt"]),
            source="auto",
        )

    oembed = _fetch_x_oembed(url)
    if oembed:
        return PostItem(
            id=make_post_id("x", url),
            platform="x",
            url=url,
            published_at=_date_from_status_url(url) or datetime.now().strftime("%Y-%m-%d"),
            title_or_caption=oembed["text"],
            views=0,
            likes=0,
            comments=0,
            kriteria=suggest_kriteria("x", oembed["text"]),
            substansi=suggest_substansi(oembed["text"]),
            source="manual",
            needs_review=True,
            note="Teks diambil via oEmbed; lengkapi views/likes/komen di Meja Kurasi.",
        )
    raise RuntimeError("Gagal membaca tweet. Gunakan akun viewer untuk login ke X atau isi manual.")


def fetch_x_month(year: int, month: int, max_scrolls: int = 12) -> tuple[list[PostItem], int]:
    """Tarik postingan X/Twitter @KantahTangsel pada bulan tertentu."""
    if is_login_browser_open():
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")

    profile_url = ACCOUNTS["x"]["url"]
    captured: dict[str, dict[str, Any]] = {}
    dom_by_url: dict[str, dict[str, str]] = {}
    followers = 0

    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=False)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()

                def on_resp(resp: Any) -> None:
                    nonlocal followers
                    if "/graphql/" in resp.url:
                        try:
                            text = resp.text()
                            data = json.loads(text)
                            _walk_x_tweets(data, captured)
                            m_fol = re.search(r'"followers_count"\s*:\s*(\d+)', text)
                            if m_fol:
                                followers = max(followers, int(m_fol.group(1)))
                        except Exception:
                            pass

                page.on("response", on_resp)
                page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
                try:
                    page.wait_for_selector('article a[href*="/status/"]', timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(1500)

                if "/i/flow/login" in page.url or "login" in page.url.lower():
                    raise RuntimeError("X/Twitter belum login. Klik 'Buka Browser Login (Akun Viewer)' terlebih dahulu lalu login.")

                # Ambil follower dari teks profil bila GraphQL belum menangkap
                if followers == 0:
                    try:
                        body_txt = page.inner_text("body")[:2500]
                        m_f = re.search(r"([\d.,]+[kKmM]?)\s+Followers", body_txt, re.I)
                        if m_f:
                            followers = parse_compact_number(m_f.group(1))
                    except Exception:
                        pass

                for _ in range(max_scrolls):
                    batch = page.evaluate(_EXTRACT_ARTICLES_JS)
                    older_in_batch = 0
                    for item in batch:
                        u = item["url"]
                        dom_by_url[u] = item
                        dt = _date_from_status_url(u)
                        if dt and dt < f"{year:04d}-{month:02d}-01":
                            older_in_batch += 1
                    if older_in_batch >= 5:
                        break
                    page.mouse.wheel(0, 2200)
                    page.wait_for_timeout(1300)
            finally:
                ctx.close()

    results: list[PostItem] = []
    seen_urls: set[str] = set()

    for c in captured.values():
        if not is_in_month(c["published_at"], year, month):
            continue
        seen_urls.add(c["url"])
        results.append(
            PostItem(
                id=make_post_id("x", c["url"]),
                platform="x",
                url=c["url"],
                published_at=c["published_at"],
                published_ts=_ts_from_status_url(c["url"]),
                title_or_caption=c["caption"],
                thumbnail=c.get("thumbnail") or "",
                views=c["views"],
                likes=c["likes"],
                comments=c["comments"],
                kriteria=suggest_kriteria("x", c["caption"]),
                substansi=suggest_substansi(c["caption"]),
                source="auto",
            )
        )

    for url, d in dom_by_url.items():
        if url in seen_urls:
            continue
        dt = _date_from_status_url(url)
        if not dt or not is_in_month(dt, year, month):
            continue
        seen_urls.add(url)
        results.append(
            PostItem(
                id=make_post_id("x", url),
                platform="x",
                url=url,
                published_at=dt,
                published_ts=_ts_from_status_url(url),
                title_or_caption=d["txt"],
                thumbnail=d.get("thumb") or "",
                views=_parse_aria_count(d["views"]),
                likes=_parse_aria_count(d["like"]),
                comments=_parse_aria_count(d["reply"]),
                kriteria=suggest_kriteria("x", d["txt"]),
                substansi=suggest_substansi(d["txt"]),
                source="auto",
            )
        )

    return results, followers
