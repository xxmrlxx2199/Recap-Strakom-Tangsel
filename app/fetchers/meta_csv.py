"""Parser Import CSV resmi dari Meta Business Suite (Instagram & Facebook)."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta
from typing import Any

from app.fetchers.base import (
    PostItem,
    is_in_month,
    make_post_id,
    normalize_url,
    parse_compact_number,
    suggest_kriteria,
    suggest_substansi,
)


def _pick_col(row_lower: dict[str, str], candidates: tuple[str, ...]) -> str:
    """Cari nilai kolom berdasarkan beberapa variasi nama header Meta (EN & ID)."""
    for cand in candidates:
        if cand in row_lower and row_lower[cand].strip():
            return row_lower[cand].strip()
    for cand in candidates:
        for k, v in row_lower.items():
            if cand in k and v.strip():
                return v.strip()
    return ""


def _parse_meta_ts(raw: str) -> tuple[str, str]:
    """Konversi format tanggal Meta CSV (umumnya PST) ke (YYYY-MM-DD, YYYY-MM-DD HH:MM:SS) WIB."""
    s = (raw or "").strip()
    if not s:
        return "", ""
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10], s[:19] if len(s) >= 19 else f"{s[:10]} 00:00:00"
    for fmt, has_time in (
        ("%m/%d/%Y %H:%M", True),
        ("%m/%d/%Y %H:%M:%S", True),
        ("%m/%d/%Y %I:%M %p", True),
        ("%m/%d/%Y %I:%M:%S %p", True),
        ("%m/%d/%Y", False),
        ("%d/%m/%Y %H:%M", True),
        ("%d/%m/%Y %H:%M:%S", True),
        ("%d/%m/%Y", False),
        ("%Y/%m/%d %H:%M:%S", True),
        ("%Y/%m/%d", False),
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if has_time:
                dt = dt + timedelta(hours=15)
            return dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return "", ""


def _detect_meta_platform(url: str, row_lower: dict[str, str], forced_platform: str | None) -> str:
    if forced_platform in ("instagram", "facebook"):
        return forced_platform
    u = url.lower()
    if "instagram.com" in u:
        return "instagram"
    if "facebook.com" in u or "fb.watch" in u:
        return "facebook"
    acct = _pick_col(row_lower, ("account name", "nama akun", "page name", "nama halaman", "account username")).lower()
    if "kantahtangsel" in acct or "instagram" in acct:
        return "instagram"
    return "facebook"


def parse_meta_csv_bytes(
    raw_bytes: bytes,
    year: int,
    month: int,
    platform_hint: str | None = None,
) -> list[PostItem]:
    """Parse file CSV export Meta Business Suite menjadi daftar PostItem."""
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    # Meta Business Suite CSV biasanya comma-separated, kadang semicolon
    sample = text[:2048]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)

    items: list[PostItem] = []
    for row in reader:
        if not row:
            continue
        row_lower = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}

        permalink = _pick_col(row_lower, ("permalink", "tautan permanen", "link", "url", "post url"))
        if not permalink or not permalink.startswith("http"):
            continue
        permalink = normalize_url(permalink)

        pub_raw = _pick_col(row_lower, ("publish time", "waktu penerbitan", "tanggal publikasi", "date", "tanggal"))
        pub, pub_ts = _parse_meta_ts(pub_raw)
        if not pub or not is_in_month(pub, year, month):
            continue

        platform = _detect_meta_platform(permalink, row_lower, platform_hint)
        caption = _pick_col(row_lower, ("description", "deskripsi", "title", "judul", "caption", "message", "pesan"))

        # Views: Meta memakai "Views", "Tayangan", "Impressions", "Plays", "3-second video views", atau "Reach"/"Jangkauan"
        views_raw = _pick_col(
            row_lower,
            (
                "views",
                "tayangan",
                "penayangan",
                "impressions",
                "impresi",
                "plays",
                "pemutaran",
                "3-second video views",
                "reach",
                "jangkauan",
            ),
        )
        likes_raw = _pick_col(
            row_lower,
            (
                "likes",
                "suka",
                "reactions",
                "tanggapan",
                "reactions, comments and shares",
            ),
        )
        comments_raw = _pick_col(row_lower, ("comments", "komentar"))

        views = parse_compact_number(views_raw)
        likes = parse_compact_number(likes_raw)
        comments = parse_compact_number(comments_raw)

        items.append(
            PostItem(
                id=make_post_id(platform, permalink),
                platform=platform,
                url=permalink,
                published_at=pub,
                published_ts=pub_ts,
                title_or_caption=caption,
                views=views,
                likes=likes,
                comments=comments,
                kriteria=suggest_kriteria(platform, caption),
                substansi=suggest_substansi(caption),
                source="auto",
                needs_review=(views == 0),
                note="Diimpor dari CSV resmi Meta Business Suite." if views > 0 else "Diimpor dari CSV Meta; periksa Views = 0.",
            )
        )

    return items
