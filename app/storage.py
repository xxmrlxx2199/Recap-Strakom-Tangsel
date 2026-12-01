"""Penyimpanan state kurasi bulanan (JSON) agar perubahan manusia tidak hilang saat refresh."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import DATA_DIR
from app.fetchers.base import PostItem, make_post_id


def _extract_ig_shortcode(url: str) -> str:
    m = re.search(r"instagram\.com/(?:p|reel|tv)/([A-Za-z0-9_-]+)", url or "", re.I)
    return m.group(1) if m else ""


def _month_file(year: int, month: int) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / f"{year:04d}-{month:02d}.json"


def load_month_state(year: int, month: int) -> dict[str, Any]:
    """Muat data kurasi untuk bulan tertentu, atau buat struktur kosong."""
    path = _month_file(year, month)
    if not path.exists():
        return {
            "year": year,
            "month": month,
            "updated_at": None,
            "followers": {
                "facebook": 0,
                "instagram": 0,
                "tiktok": 0,
                "youtube": 0,
                "x": 0,
            },
            "posts": [],
            "last_fetch": {},
        }
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("followers", {"facebook": 0, "instagram": 0, "tiktok": 0, "youtube": 0, "x": 0})
    data.setdefault("posts", [])
    data.setdefault("last_fetch", {})
    for p in data["posts"]:
        if int(p.get("views") or 0) > 0 and "Lengkapi Views" in (p.get("note") or ""):
            p["needs_review"] = False
            p["note"] = ""
    return data


def save_month_state(year: int, month: int, state: dict[str, Any]) -> dict[str, Any]:
    """Simpan state bulan ke disk."""
    path = _month_file(year, month)
    state["year"] = year
    state["month"] = month
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    with path.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return state


def merge_fetched_posts(
    year: int,
    month: int,
    platform: str,
    fetched: list[PostItem],
    follower_count: int | None = None,
    replace_auto: bool = False,
) -> dict[str, Any]:
    """Gabungkan hasil fetch baru sambil mempertahankan kurasi manusia (kriteria, substansi, included)."""
    state = load_month_state(year, month)
    existing_by_id: dict[str, dict[str, Any]] = {p["id"]: p for p in state["posts"]}
    ig_by_code: dict[str, dict[str, Any]] = {}
    for p in state["posts"]:
        if p.get("platform") == "instagram":
            c = _extract_ig_shortcode(p.get("url") or "")
            if c:
                ig_by_code[c] = p

    if replace_auto:
        # Pertahankan postingan manual dan postingan platform lain
        kept = [
            p for p in state["posts"]
            if p.get("platform") != platform or p.get("source") == "manual"
        ]
        state["posts"] = kept
        existing_by_id = {p["id"]: p for p in state["posts"]}
        ig_by_code = {}
        for p in state["posts"]:
            if p.get("platform") == "instagram":
                c = _extract_ig_shortcode(p.get("url") or "")
                if c:
                    ig_by_code[c] = p

    added = 0
    updated = 0
    for item in fetched:
        pid = item.id or make_post_id(item.platform, item.url)
        item.id = pid
        prev = existing_by_id.get(pid)
        if prev is None and item.platform == "instagram":
            c = _extract_ig_shortcode(item.url)
            if c:
                prev = ig_by_code.get(c)
        if prev is not None:
            # Pertahankan editan manusia untuk kriteria, substansi, included, dan metrik manual jika hasil baru 0
            if item.views > 0:
                prev["views"] = item.views
            if item.likes > 0:
                prev["likes"] = item.likes
            if item.comments > 0:
                prev["comments"] = item.comments
            if item.title_or_caption and (
                not prev.get("title_or_caption")
                or len(item.title_or_caption) > len(prev.get("title_or_caption") or "") + 20
            ):
                prev["title_or_caption"] = item.title_or_caption
            if item.thumbnail and not prev.get("thumbnail"):
                prev["thumbnail"] = item.thumbnail
            if item.published_at:
                prev["published_at"] = item.published_at
            if item.published_ts:
                prev["published_ts"] = item.published_ts

            effective_views = int(prev.get("views") or 0)
            if effective_views > 0:
                prev["needs_review"] = False
                if item.views > 0:
                    prev["note"] = item.note
                elif "Lengkapi Views" in (prev.get("note") or ""):
                    prev["note"] = ""
            else:
                prev["needs_review"] = item.needs_review
                prev["note"] = item.note
            updated += 1
        else:
            state["posts"].append(item.model_dump())
            existing_by_id[pid] = state["posts"][-1]
            if item.platform == "instagram":
                c = _extract_ig_shortcode(item.url)
                if c:
                    ig_by_code[c] = state["posts"][-1]
            added += 1

    if follower_count is not None and follower_count > 0:
        state["followers"][platform] = follower_count

    state["last_fetch"][platform] = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "added": added,
        "updated": updated,
        "total_fetched": len(fetched),
    }

    # Urutkan terbaru ke terlama untuk kemudahan review
    state["posts"] = _dedup_rotated_fb_posts(state["posts"])
    state["posts"].sort(key=lambda p: (p.get("published_ts") or p.get("published_at") or "", p.get("platform") or ""), reverse=True)
    return save_month_state(year, month, state)


def _dedup_rotated_fb_posts(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Meta memutar hash pfbid pada tiap ekspor CSV; gabungkan duplikat pfbid ber-caption sama (<=1 hari)."""
    fb_pfbid: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    for p in posts:
        if p.get("platform") == "facebook" and "pfbid" in (p.get("url") or "") and (p.get("title_or_caption") or "").strip():
            fb_pfbid.append(p)
        else:
            others.append(p)

    # Prioritaskan tanggal lebih baru (WIB) & views lebih besar
    fb_pfbid.sort(key=lambda p: (p.get("published_at") or "", int(p.get("views") or 0)), reverse=True)
    kept_fb: list[dict[str, Any]] = []
    for cand in fb_pfbid:
        cand_cap = (cand.get("title_or_caption") or "").strip()[:120]
        cand_dt = (cand.get("published_at") or "")[:10]
        is_dup = False
        for existing in kept_fb:
            ex_cap = (existing.get("title_or_caption") or "").strip()[:120]
            if cand_cap != ex_cap:
                continue
            ex_dt = (existing.get("published_at") or "")[:10]
            try:
                diff = abs((datetime.strptime(ex_dt, "%Y-%m-%d") - datetime.strptime(cand_dt, "%Y-%m-%d")).days)
                if diff <= 1:
                    is_dup = True
                    break
            except Exception:
                pass
        if not is_dup:
            kept_fb.append(cand)

    return others + kept_fb
