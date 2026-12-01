"""Konfigurasi akun resmi Kantah Tangsel dan mapping template spreadsheet."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Muat variabel dari .env lokal ke os.environ bila belum ada."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_dotenv()

TEMPLATES_DIR = BASE_DIR / "templates"
OUTPUT_DIR = BASE_DIR / "output"
DATA_DIR = BASE_DIR / "data"
BROWSER_PROFILE_DIR = BASE_DIR / "browser_profile"
WEB_DIR = BASE_DIR / "web"

YOUTUBE_CHANNEL_ID = "UCMGM-L4ajPea9A8q6uw6bCw"
YOUTUBE_UPLOADS_PLAYLIST_ID = "UUMGM-L4ajPea9A8q6uw6bCw"
DEFAULT_IG_ACCOUNT_ID = "17841401972636003"
DEFAULT_FB_PAGE_ID = "494470480412968"


def get_api_status() -> dict[str, bool]:
    """Status ketersediaan token/API resmi (tanpa membocorkan nilai token)."""
    return {
        "youtube_api": bool(os.environ.get("YOUTUBE_API_KEY")),
        "meta_ig_api": bool(os.environ.get("META_ACCESS_TOKEN")),
        "fb_page_api": bool(os.environ.get("FB_PAGE_ACCESS_TOKEN")),
    }

TEMPLATE_PROVINSI = TEMPLATES_DIR / "DUMMY_Provinsi_Banten_Strakom.xlsx"
TEMPLATE_KANWIL = TEMPLATES_DIR / "DUMMY_Laporan_Harian_Kanwil.xlsx"

ACCOUNTS = {
    "instagram": {
        "label": "Instagram",
        "handle": "@kantahtangsel",
        "url": "https://www.instagram.com/kantahtangsel/",
        "in_provinsi": True,
        "in_kanwil": True,
    },
    "tiktok": {
        "label": "TikTok",
        "handle": "@kantahtangsel",
        "url": "https://www.tiktok.com/@kantahtangsel",
        "in_provinsi": True,
        "in_kanwil": True,
    },
    "youtube": {
        "label": "YouTube",
        "handle": "@kantahkotatangsel",
        "url": "https://www.youtube.com/@kantahkotatangsel",
        "in_provinsi": True,
        "in_kanwil": True,
    },
    "facebook": {
        "label": "Facebook",
        "handle": "kantah.bpntangsel",
        "url": "https://www.facebook.com/kantah.bpntangsel",
        "in_provinsi": True,
        "in_kanwil": True,
    },
    "x": {
        "label": "X / Twitter",
        "handle": "@KantahTangsel",
        "url": "https://x.com/KantahTangsel",
        "in_provinsi": False,
        "in_kanwil": True,
    },
}

KRITERIA_BY_PLATFORM = {
    "facebook": ["Agenda Harian", "Campaign", "Repost", "Ucap Grafis"],
    "instagram": ["Agenda Harian", "Campaign", "Repost", "Ucap Grafis"],
    "tiktok": ["Agenda Harian", "Campaign", "Repost"],
    "youtube": ["Agenda Harian", "Campaign", "Repost"],
    "x": ["Agenda Harian", "Campaign", "Repost", "Ucap Grafis"],
}

MONTH_NAMES_ID = {
    1: "JANUARI",
    2: "FEBRUARI",
    3: "MARET",
    4: "APRIL",
    5: "MEI",
    6: "JUNI",
    7: "JULI",
    8: "AGUSTUS",
    9: "SEPTEMBER",
    10: "OKTOBER",
    11: "NOVEMBER",
    12: "DESEMBER",
}

# Kolom pada Sheet4 ("KANTOR PERTANAHAN KOTA TANGERANG SELATAN") di DUMMY_Provinsi_Banten_Strakom.xlsx
# Data dimulai pada baris 37.
PROVINSI_SHEET_NAME = "Sheet4"
PROVINSI_START_ROW = 37
PROVINSI_MAX_ROW = 1006
PROVINSI_PLATFORM_COLS = {
    "facebook": {"link": "J", "kriteria": "L", "views": "M", "likes": "N", "comments": "O", "follower_cell": "L5", "id_cell": "L3"},
    "instagram": {"link": "Q", "kriteria": "S", "views": "T", "likes": "U", "comments": "V", "follower_cell": "S5", "id_cell": "S3"},
    "tiktok": {"link": "X", "kriteria": "Z", "views": "AA", "likes": "AB", "comments": "AC", "follower_cell": "Z5", "id_cell": "Z3"},
    "youtube": {"link": "AE", "kriteria": "AG", "views": "AH", "likes": "AI", "comments": "AJ", "follower_cell": "AG5", "id_cell": "AG3"},
}

# Kolom pada sheet "KOTA TANGERANG SELATAN" di DUMMY_Laporan_Harian_Kanwil.xlsx
# Data dimulai pada baris 23.
KANWIL_SHEET_NAME = "KOTA TANGERANG SELATAN"
KANWIL_START_ROW = 23
KANWIL_MAX_ROW = 1275
KANWIL_PLATFORM_COLS = {
    "instagram": "F",
    "facebook": "G",
    "x": "H",
    "tiktok": "I",
    "youtube": "J",
}
