"""Fetcher Instagram untuk @kantahtangsel (prioritas Meta Graph API resmi, fallback Playwright)."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from playwright.sync_api import sync_playwright

from app.config import ACCOUNTS, DEFAULT_IG_ACCOUNT_ID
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


def _meta_get(url: str, token: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def _try_ig_media_views(base_api: str, media_id: str, token: str) -> tuple[int, bool]:
    """Coba ambil views via Meta Insights; kembalikan (views, permission_ok)."""
    for metric in ("views", "plays"):
        try:
            data = _meta_get(f"{base_api}/{media_id}/insights?metric={metric}", token)
            items = data.get("data") or []
            if items:
                val = (items[0].get("values") or [{}])[0].get("value") or items[0].get("total_value", {}).get("value")
                return int(val or 0), True
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            if '"code":10' in body or '"code":200' in body or e.code == 403:
                return 0, False
        except Exception:
            break
    return 0, True


def _fetch_instagram_month_api(year: int, month: int) -> tuple[list[PostItem], int]:
    """Tarik semua postingan IG bulan tertentu via Meta Graph API resmi (tanpa scraping)."""
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    ig_id = os.environ.get("IG_ACCOUNT_ID", DEFAULT_IG_ACCOUNT_ID).strip() or DEFAULT_IG_ACCOUNT_ID
    is_ig_login = token.startswith("IGA")
    base_api = "https://graph.instagram.com/v21.0" if is_ig_login else "https://graph.facebook.com/v21.0"
    node = "me" if is_ig_login else ig_id

    profile = _meta_get(f"{base_api}/{node}?fields=id,username,followers_count", token)
    followers = int(profile.get("followers_count") or 0)

    target_start = f"{year:04d}-{month:02d}-01"
    next_url: str | None = (
        f"{base_api}/{node}/media"
        "?fields=id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,like_count,comments_count"
        "&limit=50"
    )

    results: list[PostItem] = []
    insights_allowed = True

    for _ in range(12):
        if not next_url:
            break
        page_data = _meta_get(next_url, token)
        items = page_data.get("data") or []
        if not items:
            break

        reached_older = False
        for m in items:
            pub = _iso_to_wib_date(m.get("timestamp") or "")
            if not pub:
                continue
            if pub < target_start:
                reached_older = True
                continue
            if not is_in_month(pub, year, month):
                continue

            views = 0
            if insights_allowed:
                views, insights_allowed = _try_ig_media_views(base_api, m["id"], token)

            cap = m.get("caption") or ""
            permalink = (m.get("permalink") or "").strip()
            thumb_url = (m.get("thumbnail_url") or m.get("media_url") or "").strip()
            likes = int(m.get("like_count") or 0)
            comments = int(m.get("comments_count") or 0)
            needs_review = views == 0
            note = (
                "Diambil dari Meta Graph API resmi. Lengkapi Views lewat 'Import CSV Meta Business Suite' atau isi manual."
                if needs_review
                else ""
            )

            results.append(
                PostItem(
                    id=make_post_id("instagram", permalink),
                    platform="instagram",
                    url=permalink,
                    published_at=pub,
                    published_ts=_iso_to_wib_ts(m.get("timestamp") or ""),
                    title_or_caption=cap,
                    thumbnail=thumb_url,
                    views=views,
                    likes=likes,
                    comments=comments,
                    kriteria=suggest_kriteria("instagram", cap),
                    substansi=suggest_substansi(cap),
                    source="auto",
                    needs_review=needs_review,
                    note=note,
                )
            )

        if reached_older:
            break
        next_url = (page_data.get("paging") or {}).get("next")

    return results, followers


def _walk_ig_media(obj: Any, collected: dict[str, dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        code = obj.get("code") or obj.get("shortcode")
        taken_at = obj.get("taken_at") or obj.get("taken_at_timestamp")
        if code and taken_at:
            media_type = obj.get("media_type")
            product_type = obj.get("product_type") or ""
            is_video = bool(obj.get("is_video")) or media_type == 2 or product_type == "clips"
            views = (
                obj.get("play_count")
                or obj.get("ig_play_count")
                or obj.get("view_count")
                or obj.get("video_view_count")
                or 0
            )
            likes = (
                obj.get("like_count")
                or (obj.get("edge_media_preview_like") or {}).get("count")
                or (obj.get("edge_liked_by") or {}).get("count")
                or 0
            )
            comments = (
                obj.get("comment_count")
                or (obj.get("edge_media_to_comment") or {}).get("count")
                or (obj.get("edge_media_preview_comment") or {}).get("count")
                or 0
            )
            cap = ""
            if isinstance(obj.get("caption"), dict):
                cap = obj["caption"].get("text") or ""
            elif isinstance(obj.get("edge_media_to_caption"), dict):
                edges = obj["edge_media_to_caption"].get("edges") or []
                if edges:
                    cap = (edges[0].get("node") or {}).get("text") or ""

            kind = "reel" if (product_type == "clips" or is_video) else "p"
            url = f"https://www.instagram.com/{kind}/{code}/"
            prev = collected.get(code)
            entry = {
                "code": code,
                "url": url,
                "taken_at": int(taken_at),
                "caption": cap,
                "views": int(views or 0),
                "likes": int(likes or 0),
                "comments": int(comments or 0),
                "is_video": is_video,
            }
            if not prev or (entry["views"] >= prev["views"] and entry["likes"] >= prev["likes"]):
                collected[code] = entry

        for v in obj.values():
            _walk_ig_media(v, collected)
    elif isinstance(obj, list):
        for item in obj:
            _walk_ig_media(item, collected)


def _extract_ig_post_page(page: Any, url: str) -> dict[str, Any]:
    page.goto(url, wait_until="domcontentloaded", timeout=25000)
    page.wait_for_timeout(2000)

    info = page.evaluate(
        """() => {
            const timeEl = document.querySelector('time[datetime]');
            const dt = timeEl ? timeEl.getAttribute('datetime') : '';
            const metaDesc = document.querySelector('meta[name="description"]')?.content || '';
            const ogDesc = document.querySelector('meta[property="og:description"]')?.content || '';
            const bodyText = document.body ? document.body.innerText : '';
            return { dt, metaDesc, ogDesc, bodyText: bodyText.slice(0, 3000) };
        }"""
    )
    pub = info["dt"][:10] if info.get("dt") else ""
    desc = info.get("metaDesc") or info.get("ogDesc") or ""

    likes = 0
    comments = 0
    views = 0
    m_like = re.search(r"([\d.,]+[kKmM]?)\s+likes?", desc, re.I)
    if m_like:
        likes = parse_compact_number(m_like.group(1))
    m_com = re.search(r"([\d.,]+[kKmM]?)\s+comments?", desc, re.I)
    if m_com:
        comments = parse_compact_number(m_com.group(1))
    m_view = re.search(r"([\d.,]+[kKmM]?)\s+(?:views|plays)", info.get("bodyText", ""), re.I)
    if m_view:
        views = parse_compact_number(m_view.group(1))

    cap = desc
    if ":" in desc:
        cap = desc.split(":", 1)[1].strip().strip('"').strip("'")

    return {
        "url": url,
        "published_at": pub,
        "caption": cap,
        "views": views,
        "likes": likes,
        "comments": comments,
        "is_video": "/reel/" in url,
    }


def fetch_instagram_single(url: str) -> PostItem:
    """Ambil metrik satu postingan Instagram menggunakan profil browser lokal."""
    if is_login_browser_open():
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")
    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                captured: dict[str, dict[str, Any]] = {}

                def on_resp(resp: Any) -> None:
                    if "instagram.com" in resp.url and ("graphql" in resp.url or "api/v1" in resp.url):
                        try:
                            data = resp.json()
                            _walk_ig_media(data, captured)
                        except Exception:
                            pass

                page.on("response", on_resp)
                dom_data = _extract_ig_post_page(page, url)

                m_code = re.search(r"/(?:p|reel|tv)/([A-Za-z0-9_-]+)", url)
                code = m_code.group(1) if m_code else ""
                if code and code in captured:
                    c = captured[code]
                    pub = datetime.fromtimestamp(c["taken_at"]).strftime("%Y-%m-%d")
                    views = c["views"] or dom_data["views"]
                    likes = c["likes"] or dom_data["likes"]
                    comments = c["comments"] or dom_data["comments"]
                    cap = c["caption"] or dom_data["caption"]
                    is_vid = c["is_video"]
                else:
                    pub = dom_data["published_at"]
                    views = dom_data["views"]
                    likes = dom_data["likes"]
                    comments = dom_data["comments"]
                    cap = dom_data["caption"]
                    is_vid = dom_data["is_video"]
            finally:
                ctx.close()

    needs_review = views == 0
    note = "Views IG 0 (post foto/carousel tidak menampilkan views publik; isi manual dari Insights)." if needs_review and not is_vid else ""
    return PostItem(
        id=make_post_id("instagram", url),
        platform="instagram",
        url=url,
        published_at=pub,
        title_or_caption=cap,
        views=views,
        likes=likes,
        comments=comments,
        kriteria=suggest_kriteria("instagram", cap),
        substansi=suggest_substansi(cap),
        source="auto",
        needs_review=needs_review,
        note=note,
    )


def fetch_instagram_month(year: int, month: int, max_scrolls: int = 12) -> tuple[list[PostItem], int]:
    """Tarik postingan Instagram bulan tertentu (prioritas Meta Graph API resmi, fallback Playwright)."""
    if os.environ.get("META_ACCESS_TOKEN"):
        return _fetch_instagram_month_api(year, month)

    if is_login_browser_open():
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")

    profile_url = ACCOUNTS["instagram"]["url"]
    captured: dict[str, dict[str, Any]] = {}
    followers = 0

    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()

                def on_resp(resp: Any) -> None:
                    nonlocal followers
                    if "instagram.com" not in resp.url:
                        return
                    if "graphql" in resp.url or "api/v1" in resp.url:
                        try:
                            text = resp.text()
                            data = json.loads(text)
                            _walk_ig_media(data, captured)
                            m_fol = re.search(r'"follower_count"\s*:\s*(\d+)', text)
                            if m_fol:
                                followers = max(followers, int(m_fol.group(1)))
                        except Exception:
                            pass

                page.on("response", on_resp)
                page.goto(profile_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(3500)

                if "accounts/login" in page.url:
                    raise RuntimeError("Instagram belum login. Gunakan Meta API atau login dengan akun viewer di Browser Login.")

                if followers == 0:
                    try:
                        fol_txt = page.evaluate(
                            """() => {
                                const els = [...document.querySelectorAll('a[href*="followers"] span, header li span')];
                                return els.map(e => e.getAttribute('title') || e.textContent).join(' | ');
                            }"""
                        )
                        m = re.search(r"([\d.,]+[kKmM]?)", fol_txt or "")
                        if m:
                            followers = parse_compact_number(m.group(1))
                    except Exception:
                        pass

                for _ in range(max_scrolls):
                    page.mouse.wheel(0, 2200)
                    page.wait_for_timeout(1400)

                page.goto(f"{profile_url.rstrip('/')}/reels/", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(3000)
                for _ in range(max(4, max_scrolls // 2)):
                    page.mouse.wheel(0, 2200)
                    page.wait_for_timeout(1200)

                dom_links: list[str] = page.evaluate(
                    """() => [...new Set([...document.querySelectorAll('a[href*="/p/"], a[href*="/reel/"]')]
                        .map(a => a.href.split('?')[0]))]"""
                )
                for link in dom_links[:25]:
                    m_code = re.search(r"/(?:p|reel)/([A-Za-z0-9_-]+)", link)
                    if m_code and m_code.group(1) not in captured:
                        try:
                            d = _extract_ig_post_page(page, link)
                            if d["published_at"]:
                                dt_ts = int(datetime.strptime(d["published_at"], "%Y-%m-%d").timestamp())
                                captured[m_code.group(1)] = {
                                    "code": m_code.group(1),
                                    "url": link,
                                    "taken_at": dt_ts,
                                    "caption": d["caption"],
                                    "views": d["views"],
                                    "likes": d["likes"],
                                    "comments": d["comments"],
                                    "is_video": d["is_video"],
                                }
                        except Exception:
                            pass
            finally:
                ctx.close()

    results: list[PostItem] = []
    for item in captured.values():
        pub = datetime.fromtimestamp(item["taken_at"]).strftime("%Y-%m-%d")
        if not is_in_month(pub, year, month):
            continue
        views = int(item.get("views") or 0)
        needs_review = views == 0
        note = (
            "Views IG belum terbaca; lengkapi lewat Import CSV Meta Business Suite atau isi manual."
            if needs_review
            else ""
        )
        cap = item.get("caption") or ""
        results.append(
            PostItem(
                id=make_post_id("instagram", item["url"]),
                platform="instagram",
                url=item["url"],
                published_at=pub,
                title_or_caption=cap,
                views=views,
                likes=int(item.get("likes") or 0),
                comments=int(item.get("comments") or 0),
                kriteria=suggest_kriteria("instagram", cap),
                substansi=suggest_substansi(cap),
                source="auto",
                needs_review=needs_review,
                note=note,
            )
        )

    return results, followers
