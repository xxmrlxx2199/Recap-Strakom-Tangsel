"""Fetcher Facebook untuk halaman kantah.bpntangsel via Playwright persistent session."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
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

_ID_MONTHS = {
    "januari": 1, "jan": 1,
    "februari": 2, "feb": 2,
    "maret": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "jun": 6,
    "juli": 7, "jul": 7,
    "agustus": 8, "agu": 8, "aug": 8,
    "september": 9, "sep": 9,
    "oktober": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11,
    "desember": 12, "des": 12, "dec": 12,
}


def _parse_fb_date(raw: str, default_year: int) -> str:
    """Konversi teks tanggal Facebook (ID/EN, relatif atau absolut) ke YYYY-MM-DD."""
    txt = (raw or "").strip().lower()
    if not txt:
        return ""
    now = datetime.now()
    if any(k in txt for k in ("baru saja", "just now", "mnt", "min", "jam", "hr", "hrs", "hour")):
        return now.strftime("%Y-%m-%d")
    if "kemarin" in txt or "yesterday" in txt:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    m_days = re.search(r"(\d+)\s*(?:hari|h|d|days?)\b", txt)
    if m_days and "bulan" not in txt:
        return (now - timedelta(days=int(m_days.group(1)))).strftime("%Y-%m-%d")

    # Pola '12 November 2026' atau '12 November' atau 'November 12, 2026'
    m1 = re.search(r"(\d{1,2})\s+([a-z]+)(?:\s+(\d{4}))?", txt)
    if m1 and m1.group(2) in _ID_MONTHS:
        day = int(m1.group(1))
        mon = _ID_MONTHS[m1.group(2)]
        yr = int(m1.group(3)) if m1.group(3) else default_year
        return f"{yr:04d}-{mon:02d}-{day:02d}"

    m2 = re.search(r"([a-z]+)\s+(\d{1,2})(?:,\s*(\d{4}))?", txt)
    if m2 and m2.group(1) in _ID_MONTHS:
        mon = _ID_MONTHS[m2.group(1)]
        day = int(m2.group(2))
        yr = int(m2.group(3)) if m2.group(3) else default_year
        return f"{yr:04d}-{mon:02d}-{day:02d}"

    return ""


def _parse_fb_article_metrics(text: str) -> tuple[int, int, int]:
    """Ekstrak views, likes, comments dari teks kartu post Facebook."""
    views = 0
    likes = 0
    comments = 0

    m_view = re.search(r"([\d.,]+\s*[kKmMrRbBjJtT]*)\s*(?:tayangan|views|plays|ditonton)", text, re.I)
    if m_view:
        views = parse_compact_number(m_view.group(1))

    m_com = re.search(r"([\d.,]+\s*[kKmMrRbBjJtT]*)\s*(?:komentar|comments?)", text, re.I)
    if m_com:
        comments = parse_compact_number(m_com.group(1))

    # Likes biasanya di baris "Semua tanggapan: 25" atau angka standalone dekat reaksi
    m_like = re.search(r"(?:semua tanggapan|all reactions)[:\s]*([\d.,]+\s*[kKmMrRbBjJtT]*)", text, re.I)
    if m_like:
        likes = parse_compact_number(m_like.group(1))
    else:
        m_like2 = re.search(r"([\d.,]+\s*[kKmMrRbBjJtT]*)\s*(?:suka|likes?)", text, re.I)
        if m_like2:
            likes = parse_compact_number(m_like2.group(1))

    return views, likes, comments


def fetch_facebook_single(url: str) -> PostItem:
    """Ambil metrik satu link postingan Facebook via Playwright."""
    if is_login_browser_open():
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")
    now_year = datetime.now().year
    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(3000)
                data = page.evaluate(
                    """() => {
                        const text = document.body ? document.body.innerText : '';
                        const title = document.querySelector('meta[property="og:description"]')?.content
                                   || document.querySelector('meta[name="description"]')?.content || '';
                        const timeLinks = [...document.querySelectorAll('a[href*="/posts/"], a[href*="/reel/"], a[href*="story_fbid"], span[id] a')]
                            .map(a => a.innerText || a.getAttribute('aria-label') || '')
                            .filter(Boolean);
                        return { text: text.slice(0, 4000), title, timeLinks };
                    }"""
                )
            finally:
                ctx.close()

    views, likes, comments = _parse_fb_article_metrics(data.get("text", ""))
    pub = ""
    for cand in data.get("timeLinks", []):
        pub = _parse_fb_date(cand, now_year)
        if pub:
            break
    if not pub:
        pub = datetime.now().strftime("%Y-%m-%d")

    cap = data.get("title") or ""
    needs_review = views == 0
    return PostItem(
        id=make_post_id("facebook", url),
        platform="facebook",
        url=url,
        published_at=pub,
        title_or_caption=cap,
        views=views,
        likes=likes,
        comments=comments,
        kriteria=suggest_kriteria("facebook", cap),
        substansi=suggest_substansi(cap),
        source="auto",
        needs_review=needs_review,
        note="Periksa Views FB (postingan non-video tidak menampilkan views publik)." if needs_review else "",
    )


def fetch_facebook_month(year: int, month: int, max_scrolls: int = 12) -> tuple[list[PostItem], int]:
    """Tarik postingan Facebook Page kantah.bpntangsel pada bulan tertentu."""
    if is_login_browser_open():
        raise RuntimeError("Tutup dulu jendela browser login sebelum menarik data.")

    page_url = ACCOUNTS["facebook"]["url"]
    followers = 0
    raw_posts: list[dict[str, Any]] = []

    lock = get_browser_lock()
    with lock:
        with sync_playwright() as p:
            ctx = launch_persistent(p, headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(3500)

                if "login" in page.url.lower():
                    raise RuntimeError("Facebook belum login. Klik 'Buka Browser Login' terlebih dahulu lalu login ke Facebook.")

                # Coba ambil follower dari header halaman
                try:
                    header_txt = page.evaluate("() => document.body ? document.body.innerText.slice(0, 2000) : ''")
                    m_fol = re.search(r"([\d.,]+\s*[kKmMrRbBjJtT]*)\s*(?:pengikut|followers)", header_txt, re.I)
                    if m_fol:
                        followers = parse_compact_number(m_fol.group(1))
                except Exception:
                    pass

                for _ in range(max_scrolls):
                    page.mouse.wheel(0, 2400)
                    page.wait_for_timeout(1500)

                raw_posts = page.evaluate(
                    """() => {
                        const articles = [...document.querySelectorAll('[role="article"]')];
                        const out = [];
                        for (const art of articles) {
                            const links = [...art.querySelectorAll('a[href]')]
                                .map(a => ({ href: a.href, text: (a.innerText || '').trim(), aria: a.getAttribute('aria-label') || '' }));
                            const postLink = links.find(l =>
                                l.href.includes('/posts/') ||
                                l.href.includes('/reel/') ||
                                l.href.includes('/videos/') ||
                                l.href.includes('photo/?fbid=') ||
                                l.href.includes('photo?fbid=') ||
                                l.href.includes('permalink.php')
                            );
                            if (!postLink) continue;
                            const msgEl = art.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]');
                            const caption = msgEl ? msgEl.innerText : '';
                            const fullText = art.innerText || '';
                            const dateCand = links
                                .filter(l => l.text && l.text.length < 40)
                                .map(l => l.aria || l.text);
                            out.push({
                                url: postLink.href.split('&__cft__')[0].split('?__cft__')[0],
                                caption,
                                fullText,
                                dateCand,
                            });
                        }
                        return out;
                    }"""
                )
            finally:
                ctx.close()

    seen: set[str] = set()
    results: list[PostItem] = []
    for item in raw_posts:
        url = item["url"]
        if url in seen:
            continue
        seen.add(url)

        pub = ""
        for cand in item.get("dateCand", []):
            pub = _parse_fb_date(cand, year)
            if pub:
                break
        if not pub:
            # Coba cari pola tanggal di 400 karakter pertama teks artikel
            pub = _parse_fb_date(item.get("fullText", "")[:400], year)
        if not pub or not is_in_month(pub, year, month):
            continue

        views, likes, comments = _parse_fb_article_metrics(item.get("fullText", ""))
        cap = item.get("caption") or ""
        needs_review = views == 0
        note = "Views FB 0 (postingan non-video atau perlu cek Meta Business Suite)." if needs_review else ""

        results.append(
            PostItem(
                id=make_post_id("facebook", url),
                platform="facebook",
                url=url,
                published_at=pub,
                title_or_caption=cap,
                views=views,
                likes=likes,
                comments=comments,
                kriteria=suggest_kriteria("facebook", cap),
                substansi=suggest_substansi(cap),
                source="auto",
                needs_review=needs_review,
                note=note,
            )
        )

    return results, followers
