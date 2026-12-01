"""Model data postingan, helper normalisasi metrik, dan auto-saran Kriteria."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from app.config import KRITERIA_BY_PLATFORM


class PostItem(BaseModel):
    """Representasi satu postingan media sosial di meja review."""

    id: str
    platform: str  # youtube | tiktok | instagram | facebook | x
    url: str
    published_at: str  # YYYY-MM-DD
    published_ts: str = ""  # YYYY-MM-DD HH:MM:SS (WIB) untuk urutan kronologis dalam 1 hari
    title_or_caption: str = ""
    thumbnail: str = ""
    views: int = 0
    likes: int = 0
    comments: int = 0
    kriteria: str = "Agenda Harian"
    substansi: str = ""
    included: bool = True
    source: str = "auto"  # auto | manual
    needs_review: bool = False
    note: str = ""


def make_post_id(platform: str, url: str) -> str:
    """Buat ID stabil berbasis platform dan URL kanonik."""
    clean_url = normalize_url(url)
    digest = hashlib.sha1(f"{platform}:{clean_url}".encode("utf-8")).hexdigest()[:12]
    return f"{platform}_{digest}"


def normalize_url(url: str) -> str:
    """Rapikan URL dengan menghapus query tracking yang tidak perlu."""
    u = (url or "").strip()
    if not u:
        return ""
    if "youtube.com/watch" in u:
        m = re.search(r"[?&]v=([A-Za-z0-9_-]+)", u)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}"
    # Untuk IG/FB/TikTok/X, buang tracking utm_* / igshid / s=20 tapi pertahankan param penting FB
    if "facebook.com" in u:
        return u.split("&__tn__")[0]
    return u.split("?")[0].rstrip("/")


def parse_compact_number(raw: Any) -> int:
    """Konversi string angka ringkas (misal '1.2K', '3,4 rb', '1,5 jt', '450') ke int."""
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(raw))
    text = str(raw).strip().lower()
    if not text:
        return 0
    # Tangani angka ribuan/jutaan dalam format EN atau ID
    mult = 1
    if any(suffix in text for suffix in ("jt", "juta", "m")):
        mult = 1_000_000
    elif any(suffix in text for suffix in ("rb", "ribu", "k")):
        mult = 1_000

    cleaned = re.sub(r"[^\d.,]", "", text)
    if not cleaned:
        return 0

    if mult > 1:
        cleaned = cleaned.replace(",", ".")
        try:
            return int(float(cleaned) * mult)
        except ValueError:
            return 0

    # Tanpa suffix K/M: hapus pemisah ribuan titik/koma
    digits = re.sub(r"[^\d]", "", cleaned)
    return int(digits) if digits else 0


def suggest_kriteria(platform: str, caption: str) -> str:
    """Beri saran awal Kriteria dari caption (tetap bisa diubah manusia di UI)."""
    allowed = KRITERIA_BY_PLATFORM.get(platform, ["Agenda Harian", "Campaign", "Repost"])
    text = (caption or "").lower()

    if any(k in text for k in ("repost", "regran", "menteri", "kementerian atr", "kanwil bpn", "nusron", "sobat atr")):
        if "Repost" in allowed:
            return "Repost"
    if any(k in text for k in ("ucapan", "selamat hari", "dirgahayu", "hari besar", "maulid", "idul", "natal", "tahun baru", "memperingati")):
        if "Ucap Grafis" in allowed:
            return "Ucap Grafis"
    if any(k in text for k in ("sertipikat elektronik", "ptsl", "pelataran", "royalti", "sentuh tanahku", "ayo ", "tips", "edukasi", "kampanye", "sosialisasi", "waspada", "anti korupsi", "zona integritas")):
        if "Campaign" in allowed:
            return "Campaign"
    return "Agenda Harian"


def suggest_substansi(caption: str) -> str:
    """Ambil ringkasan singkat substansi pemberitaan dari baris pertama caption."""
    if not caption:
        return ""
    first_line = caption.strip().splitlines()[0].strip()
    # Bersihkan hashtag berlebih di akhir
    first_line = re.sub(r"(\s*#[\w\d_]+)+$", "", first_line).strip()
    if len(first_line) > 120:
        return first_line[:117].rstrip() + "..."
    return first_line


def is_in_month(date_str: str, year: int, month: int) -> bool:
    """Cek apakah tanggal YYYY-MM-DD berada pada tahun dan bulan target."""
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return dt.year == year and dt.month == month
    except Exception:
        return False
