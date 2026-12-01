"""Exporter hasil kurasi ke dua file dummy Excel (Provinsi Banten & Laporan Harian Kanwil)."""

from __future__ import annotations

import difflib
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Font

from app.config import (
    KANWIL_MAX_ROW,
    KANWIL_PLATFORM_COLS,
    KANWIL_SHEET_NAME,
    KANWIL_START_ROW,
    MONTH_NAMES_ID,
    OUTPUT_DIR,
    PROVINSI_MAX_ROW,
    PROVINSI_PLATFORM_COLS,
    PROVINSI_SHEET_NAME,
    PROVINSI_START_ROW,
    TEMPLATE_KANWIL,
    TEMPLATE_PROVINSI,
)


def compute_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Hitung ringkasan total post, views, likes, comments, engagement per platform."""
    summary: dict[str, dict[str, int]] = {}
    for plat in ("facebook", "instagram", "tiktok", "youtube", "x"):
        summary[plat] = {
            "posts": 0,
            "views": 0,
            "likes": 0,
            "comments": 0,
            "engagement": 0,
            "needs_review": 0,
        }

    for p in state.get("posts", []):
        if not p.get("included", True):
            continue
        plat = p.get("platform", "")
        if plat not in summary:
            continue
        v = int(p.get("views") or 0)
        l = int(p.get("likes") or 0)
        c = int(p.get("comments") or 0)
        summary[plat]["posts"] += 1
        summary[plat]["views"] += v
        summary[plat]["likes"] += l
        summary[plat]["comments"] += c
        summary[plat]["engagement"] += v + l + c
        if p.get("needs_review"):
            summary[plat]["needs_review"] += 1

    return summary


def export_provinsi_excel(state: dict[str, Any]) -> Path:
    """Isi DUMMY_Provinsi_Banten_Strakom_<YYYY-MM>.xlsx dengan tetap menjaga rumus & media online."""
    if not TEMPLATE_PROVINSI.exists():
        raise FileNotFoundError(f"Template Provinsi tidak ditemukan: {TEMPLATE_PROVINSI}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    year = int(state["year"])
    month = int(state["month"])
    month_label = MONTH_NAMES_ID.get(month, str(month))

    out_path = OUTPUT_DIR / f"DUMMY_Provinsi_Banten_Strakom_{year:04d}-{month:02d}.xlsx"
    shutil.copy2(TEMPLATE_PROVINSI, out_path)

    wb = openpyxl.load_workbook(out_path)
    ws = wb[PROVINSI_SHEET_NAME]
    ws["D6"] = f"PERIODE BULAN {month_label}"

    followers = state.get("followers", {})
    posts = [p for p in state.get("posts", []) if p.get("included", True)]

    for plat, cols in PROVINSI_PLATFORM_COLS.items():
        if followers.get(plat):
            ws[cols["follower_cell"]] = int(followers[plat])

        plat_posts = [p for p in posts if p.get("platform") == plat]
        plat_posts.sort(key=lambda x: x.get("published_at") or "")

        row = PROVINSI_START_ROW
        for p in plat_posts:
            if row > PROVINSI_MAX_ROW:
                break
            ws[f"{cols['link']}{row}"] = p.get("url", "")
            ws[f"{cols['kriteria']}{row}"] = p.get("kriteria") or "Agenda Harian"
            ws[f"{cols['views']}{row}"] = int(p.get("views") or 0)
            ws[f"{cols['likes']}{row}"] = int(p.get("likes") or 0)
            ws[f"{cols['comments']}{row}"] = int(p.get("comments") or 0)
            row += 1

        # Bersihkan baris sisa dari template jika sebelumnya ada isi lama di kolom sosmed
        while row <= min(ws.max_row, PROVINSI_MAX_ROW):
            has_val = any(
                ws[f"{cols[k]}{row}"].value is not None
                for k in ("link", "kriteria", "views", "likes", "comments")
            )
            if has_val:
                for k in ("link", "kriteria", "views", "likes", "comments"):
                    ws[f"{cols[k]}{row}"] = None
            row += 1

    wb.save(out_path)
    return out_path


def export_kanwil_excel(state: dict[str, Any]) -> Path:
    """Isi DUMMY_Laporan_Harian_Kanwil_<YYYY-MM>.xlsx pada sheet KOTA TANGERANG SELATAN."""
    if not TEMPLATE_KANWIL.exists():
        raise FileNotFoundError(f"Template Kanwil tidak ditemukan: {TEMPLATE_KANWIL}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    year = int(state["year"])
    month = int(state["month"])
    month_label = MONTH_NAMES_ID.get(month, str(month))

    out_path = OUTPUT_DIR / f"DUMMY_Laporan_Harian_Kanwil_{year:04d}-{month:02d}.xlsx"
    shutil.copy2(TEMPLATE_KANWIL, out_path)

    wb = openpyxl.load_workbook(out_path)
    ws = wb[KANWIL_SHEET_NAME]
    ws["A3"] = f"PERIODE {month_label}"

    posts = [
        p for p in state.get("posts", [])
        if p.get("included", True) and p.get("platform") in KANWIL_PLATFORM_COLS
    ]
    posts.sort(key=lambda x: (x.get("published_at") or "", x.get("platform") or ""))

    row = KANWIL_START_ROW
    for idx, p in enumerate(posts, start=1):
        if row > KANWIL_MAX_ROW:
            break
        col = KANWIL_PLATFORM_COLS[p["platform"]]
        date_val: Any = p.get("published_at") or ""
        try:
            date_val = datetime.strptime(str(date_val)[:10], "%Y-%m-%d")
        except Exception:
            pass

        ws[f"A{row}"] = date_val
        ws[f"B{row}"] = idx
        # Kosongkan semua kolom sosmed di baris ini dulu agar bersih, lalu isi platform terkait
        for c in KANWIL_PLATFORM_COLS.values():
            ws[f"{c}{row}"] = None
        ws[f"{col}{row}"] = p.get("url", "")
        ws[f"L{row}"] = p.get("substansi") or (p.get("title_or_caption") or "")[:120]
        row += 1

    wb.save(out_path)
    return out_path


def export_all_excel(state: dict[str, Any]) -> dict[str, str]:
    """Generate kedua file dummy Excel dan kembalikan path-nya."""
    p1 = export_provinsi_excel(state)
    p2 = export_kanwil_excel(state)
    return {
        "provinsi_path": str(p1),
        "provinsi_name": p1.name,
        "kanwil_path": str(p2),
        "kanwil_name": p2.name,
    }


_STOPWORDS = {
    "halo", "hallo", "sobatrbpn", "sobat", "tangsel", "tangerang", "selatan",
    "kantah", "kantor", "pertanahan", "kota", "bpn", "atr", "atrbpn", "kementerian",
    "shorts", "video", "reels", "warga", "kami", "yang", "dan", "di", "ke", "dari",
    "untuk", "dengan", "ini", "itu", "pada", "dalam", "ada", "akan", "bisa", "ya",
}


def _norm_content(text: str) -> str:
    """Normalisasi caption/judul untuk pencocokan konten lintas platform."""
    s = (text or "").lower()
    s = re.sub(r"^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+\d{1,2}\b\s*", " ", s)
    s = re.sub(r"^\d{1,2}\s+(?:januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\s+\d{4}[.,]?\s*", " ", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"[#@]\w+", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _content_tokens(norm: str) -> set[str]:
    return {t for t in norm.split() if len(t) >= 3 and t not in _STOPWORDS}


def _date_diff_days(d1: str, d2: str) -> int:
    try:
        dt1 = datetime.strptime(d1[:10], "%Y-%m-%d")
        dt2 = datetime.strptime(d2[:10], "%Y-%m-%d")
        return abs((dt1 - dt2).days)
    except Exception:
        return 999


def _is_compatible_type(ig_post: dict[str, Any], other_post: dict[str, Any]) -> bool:
    """Untuk Facebook crosspost: IG Reel harus bertemu FB Reel, IG Post (/p/) bertemu FB Post."""
    if other_post.get("platform") != "facebook":
        return True
    ig_url = (ig_post.get("url") or "").lower()
    fb_url = (other_post.get("url") or "").lower()
    ig_is_reel = "/reel/" in ig_url
    fb_is_reel = "/reel/" in fb_url or "/videos/" in fb_url
    return ig_is_reel == fb_is_reel


def _match_score(ig_post: dict[str, Any], other_post: dict[str, Any]) -> float:
    """Hitung skor kemiripan konten (Instagram sebagai home, platform lain boleh late post)."""
    if not _is_compatible_type(ig_post, other_post):
        return 0.0

    ig_norm = _norm_content(ig_post.get("title_or_caption") or "")
    raw_ot = other_post.get("title_or_caption") or ""
    ot_norm = _norm_content(raw_ot)
    # Jangan tebak otomatis bila caption kosong atau terlalu pendek
    if len(ig_norm) < 12 or len(ot_norm) < 10:
        return 0.0

    # Untuk YouTube yang menyimpan "title\ndesc", cek juga bagian deskripsi secara terpisah
    ot_variants = [ot_norm]
    if "\n" in raw_ot:
        desc_part = _norm_content(raw_ot.split("\n", 1)[1])
        if len(desc_part) >= 12:
            ot_variants.append(desc_part)

    best_text_score = 0.0
    t_ig = _content_tokens(ig_norm)
    ig_sample = ig_norm[:240]
    is_youtube = other_post.get("platform") == "youtube"

    for cand_norm in ot_variants:
        prefix_len = min(50, len(ig_norm), len(cand_norm))
        if prefix_len >= 18 and ig_norm[:prefix_len] == cand_norm[:prefix_len]:
            best_text_score = 0.98
            break

        cand_sample = cand_norm[:240]
        seq_ratio = difflib.SequenceMatcher(None, ig_sample, cand_sample).ratio()

        t_ot = _content_tokens(cand_norm)
        jaccard = len(t_ig & t_ot) / len(t_ig | t_ot) if (t_ig and t_ot) else 0.0

        title_bonus = 0.0
        # Subset-kata hanya berlaku untuk judul pendek YouTube, bukan caption panjang FB/TikTok/X
        if is_youtube and len(cand_norm) <= 85 and t_ot:
            overlap = len(t_ot & t_ig)
            coverage = overlap / len(t_ot)
            if overlap >= 2 and coverage >= 0.70:
                title_bonus = 0.68 + (0.20 * coverage)

        best_text_score = max(best_text_score, seq_ratio, jaccard, title_bonus)

    score = best_text_score

    # Platform lain umumnya tayang bersamaan atau setelah IG (late post).
    # Beri sedikit bonus bila other_date >= ig_date, dan penalti ringan bila jauh sebelum IG.
    ig_dt = (ig_post.get("published_at") or "")[:10]
    ot_dt = (other_post.get("published_at") or "")[:10]
    if ig_dt and ot_dt:
        try:
            delta = (datetime.strptime(ot_dt, "%Y-%m-%d") - datetime.strptime(ig_dt, "%Y-%m-%d")).days
            if delta >= 0:
                score += 0.02
            elif delta < -2:
                score *= 0.85
        except Exception:
            pass
    return min(score, 1.0)


def _build_combined_rows(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sandingkan postingan lintas platform (1 baris per konten) berdasarkan kemiripan caption/judul."""
    by_plat: dict[str, list[dict[str, Any]]] = {
        "instagram": [],
        "facebook": [],
        "tiktok": [],
        "youtube": [],
        "x": [],
    }
    for p in posts:
        plat = p.get("platform")
        if plat in by_plat:
            by_plat[plat].append(p)

    ig_list = sorted(by_plat["instagram"], key=lambda x: x.get("published_ts") or x.get("published_at") or "")
    rows: list[dict[str, Any]] = [
        {
            "date": p.get("published_at") or "",
            "ts": p.get("published_ts") or p.get("published_at") or "",
            "thumbnail": p.get("thumbnail") or "",
            "instagram": p.get("url") or "",
            "facebook": "",
            "tiktok": "",
            "youtube": "",
            "x": "",
            "_ig_post": p,
        }
        for p in ig_list
    ]

    unmatched_rows: list[dict[str, Any]] = []

    for plat in ("facebook", "tiktok", "youtube", "x"):
        candidates = sorted(by_plat[plat], key=lambda x: x.get("published_ts") or x.get("published_at") or "")
        scored_pairs: list[tuple[float, int, int]] = []
        for c_idx, ot in enumerate(candidates):
            for r_idx, row in enumerate(rows):
                sc = _match_score(row["_ig_post"], ot)
                if sc >= 0.62:
                    scored_pairs.append((sc, r_idx, c_idx))

        # Greedy 1-to-1 best-match
        scored_pairs.sort(key=lambda x: x[0], reverse=True)
        used_rows: set[int] = set()
        used_cands: set[int] = set()
        for sc, r_idx, c_idx in scored_pairs:
            if r_idx in used_rows or c_idx in used_cands:
                continue
            used_rows.add(r_idx)
            used_cands.add(c_idx)
            rows[r_idx][plat] = candidates[c_idx].get("url") or ""

        # Khusus Facebook tanpa caption (misal FB Reel dari CSV yang deskripsinya kosong):
        # Cocokkan 1-to-1 hanya bila hanya ada 1 IG bertipe sama (Reel/Post) yang belum berpasangan pada tanggal sama atau +1 hari (efek PST->WIB).
        if plat == "facebook":
            for c_idx, ot in enumerate(candidates):
                if c_idx in used_cands or (ot.get("title_or_caption") or "").strip():
                    continue
                ot_dt = (ot.get("published_at") or "")[:10]
                if not ot_dt:
                    continue
                eligible_rows = []
                for r_idx, row in enumerate(rows):
                    if r_idx in used_rows or not _is_compatible_type(row["_ig_post"], ot):
                        continue
                    ig_dt = (row["_ig_post"].get("published_at") or "")[:10]
                    try:
                        delta = (datetime.strptime(ig_dt, "%Y-%m-%d") - datetime.strptime(ot_dt, "%Y-%m-%d")).days
                        if delta in (0, 1):
                            eligible_rows.append(r_idx)
                    except Exception:
                        pass
                if len(eligible_rows) == 1:
                    r_idx = eligible_rows[0]
                    used_rows.add(r_idx)
                    used_cands.add(c_idx)
                    rows[r_idx][plat] = ot.get("url") or ""

        for c_idx, ot in enumerate(candidates):
            if c_idx not in used_cands:
                ot_dt = ot.get("published_at") or ""
                unmatched_rows.append(
                    {
                        "date": ot_dt,
                        "ts": ot.get("published_ts") or (f"{ot_dt} 23:59:59" if ot_dt else ""),
                        "thumbnail": "",
                        "instagram": "",
                        "facebook": ot.get("url") or "" if plat == "facebook" else "",
                        "tiktok": ot.get("url") or "" if plat == "tiktok" else "",
                        "youtube": ot.get("url") or "" if plat == "youtube" else "",
                        "x": ot.get("url") or "" if plat == "x" else "",
                    }
                )

    all_rows = rows + unmatched_rows
    all_rows.sort(key=lambda x: x.get("ts") or x.get("date") or "")
    return all_rows


def _safe_http_url(url: str) -> str:
    """Pastikan hanya URL http/https yang boleh masuk ke formula HYPERLINK/IMAGE."""
    u = (url or "").strip()
    if u.startswith(("https://", "http://")):
        return u.replace('"', '""')
    return ""


def _set_hyperlink_cell(ws: Any, row: int, col: int, url: str, link_font: Font) -> None:
    """Tulis URL sebagai formula HYPERLINK agar langsung bisa diklik di Google Sheets & Excel."""
    safe = _safe_http_url(url)
    if not safe:
        return
    cell = ws.cell(row, col, f'=HYPERLINK("{safe}", "{safe}")')
    cell.font = link_font


def export_clean_sheets_xlsx(state: dict[str, Any]) -> Path:
    """Buat spreadsheet bersih berisi tab Gabungan_Konten + 5 tab terpisah per socmed dengan link klikable."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    year = int(state["year"])
    month = int(state["month"])
    out_path = OUTPUT_DIR / f"Rekap_Socmed_{year:04d}-{month:02d}.xlsx"

    wb = openpyxl.Workbook()
    default_ws = wb.active

    posts = [p for p in state.get("posts", []) if p.get("included", True)]
    bold_font = Font(bold=True)
    link_font = Font(color="1155CC", underline="single")

    # 1. Sheet Gabungan_Konten: Tanggal | Thumbnail (IG) | Instagram | Facebook | TikTok | YouTube | Twitter
    ws_comb = wb.create_sheet(title="Gabungan_Konten")
    ws_comb.append(["Tanggal", "Thumbnail", "Instagram", "Facebook", "TikTok", "YouTube", "Twitter"])
    for c_idx in range(1, 8):
        ws_comb.cell(1, c_idx).font = bold_font
    ws_comb.freeze_panes = "A2"

    combined = _build_combined_rows(posts)
    for r_idx, item in enumerate(combined, start=2):
        ws_comb.cell(r_idx, 1, item["date"])
        thumb = _safe_http_url(item.get("thumbnail") or "")
        if thumb:
            ws_comb.cell(r_idx, 2, f'=IMAGE("{thumb}")')
            ws_comb.row_dimensions[r_idx].height = 64
        _set_hyperlink_cell(ws_comb, r_idx, 3, item.get("instagram") or "", link_font)
        _set_hyperlink_cell(ws_comb, r_idx, 4, item.get("facebook") or "", link_font)
        _set_hyperlink_cell(ws_comb, r_idx, 5, item.get("tiktok") or "", link_font)
        _set_hyperlink_cell(ws_comb, r_idx, 6, item.get("youtube") or "", link_font)
        _set_hyperlink_cell(ws_comb, r_idx, 7, item.get("x") or "", link_font)

    ws_comb.column_dimensions["A"].width = 13
    ws_comb.column_dimensions["B"].width = 15
    for col_letter in ("C", "D", "E", "F", "G"):
        ws_comb.column_dimensions[col_letter].width = 46

    # 2. Tab terpisah per socmed: Tanggal | Link | Views | Likes | Comments
    tabs = [
        ("instagram", "Instagram"),
        ("facebook", "Facebook"),
        ("tiktok", "TikTok"),
        ("youtube", "YouTube"),
        ("x", "X_Twitter"),
    ]

    for plat_key, sheet_title in tabs:
        ws = wb.create_sheet(title=sheet_title)
        ws.append(["Tanggal", "Link", "Views", "Likes", "Comments"])
        for col_idx in range(1, 6):
            ws.cell(1, col_idx).font = bold_font
        ws.freeze_panes = "A2"

        plat_posts = [p for p in posts if p.get("platform") == plat_key]
        plat_posts.sort(key=lambda x: x.get("published_ts") or x.get("published_at") or "")

        for r_idx, p in enumerate(plat_posts, start=2):
            ws.cell(r_idx, 1, p.get("published_at") or "")
            _set_hyperlink_cell(ws, r_idx, 2, p.get("url") or "", link_font)
            ws.cell(r_idx, 3, int(p.get("views") or 0))
            ws.cell(r_idx, 4, int(p.get("likes") or 0))
            ws.cell(r_idx, 5, int(p.get("comments") or 0))

        ws.column_dimensions["A"].width = 14
        ws.column_dimensions["B"].width = 62
        ws.column_dimensions["C"].width = 12
        ws.column_dimensions["D"].width = 12
        ws.column_dimensions["E"].width = 12

    wb.remove(default_ws)
    wb.save(out_path)
    return out_path


def build_clean_sheets_payload(state: dict[str, Any]) -> dict[str, Any]:
    """Bangun payload JSON 6 tab (Gabungan_Konten + 5 socmed) untuk sync ke Google Sheets."""
    posts = [p for p in state.get("posts", []) if p.get("included", True)]
    combined = _build_combined_rows(posts)

    def _hl(url: str) -> str:
        safe = _safe_http_url(url)
        return f'=HYPERLINK("{safe}", "{safe}")' if safe else ""

    def _img(url: str) -> str:
        safe = _safe_http_url(url)
        return f'=IMAGE("{safe}")' if safe else ""

    sheets: dict[str, list[list[Any]]] = {}
    comb_rows: list[list[Any]] = [["Tanggal", "Thumbnail", "Instagram", "Facebook", "TikTok", "YouTube", "Twitter"]]
    for item in combined:
        comb_rows.append([
            item["date"],
            _img(item.get("thumbnail") or ""),
            _hl(item.get("instagram") or ""),
            _hl(item.get("facebook") or ""),
            _hl(item.get("tiktok") or ""),
            _hl(item.get("youtube") or ""),
            _hl(item.get("x") or ""),
        ])
    sheets["Gabungan_Konten"] = comb_rows

    tabs = [
        ("instagram", "Instagram"),
        ("facebook", "Facebook"),
        ("tiktok", "TikTok"),
        ("youtube", "YouTube"),
        ("x", "X_Twitter"),
    ]
    for plat_key, sheet_title in tabs:
        plat_rows: list[list[Any]] = [["Tanggal", "Link", "Views", "Likes", "Comments"]]
        plat_posts = [p for p in posts if p.get("platform") == plat_key]
        plat_posts.sort(key=lambda x: x.get("published_ts") or x.get("published_at") or "")
        for p in plat_posts:
            plat_rows.append([
                p.get("published_at") or "",
                _hl(p.get("url") or ""),
                int(p.get("views") or 0),
                int(p.get("likes") or 0),
                int(p.get("comments") or 0),
            ])
        sheets[sheet_title] = plat_rows

    return {
        "year": int(state["year"]),
        "month": int(state["month"]),
        "sheets": sheets,
    }
