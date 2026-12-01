"""Backend FastAPI untuk aplikasi Review & Otomasi Laporan Strakom Kantah Tangsel."""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from app.config import ACCOUNTS, DATA_DIR, KRITERIA_BY_PLATFORM, MONTH_NAMES_ID, OUTPUT_DIR, WEB_DIR, get_api_status
from app.exporter import build_clean_sheets_payload, compute_summary, export_all_excel, export_clean_sheets_xlsx
from app.fetchers.base import PostItem, make_post_id, normalize_url
from app.fetchers.browser_session import check_login_status, open_login_window
from app.fetchers.facebook import fetch_facebook_month, fetch_facebook_single
from app.fetchers.instagram import fetch_instagram_month, fetch_instagram_single
from app.fetchers.meta_csv import parse_meta_csv_bytes
from app.fetchers.tiktok import fetch_tiktok_month, fetch_tiktok_single
from app.fetchers.x_twitter import fetch_x_month, fetch_x_single
from app.fetchers.youtube import fetch_youtube_month, fetch_youtube_single
from app.storage import load_month_state, merge_fetched_posts, save_month_state

app = FastAPI(title="Otomasi Laporan Strakom Kantah Tangsel")

_ALLOWED_LOCAL_ORIGINS = {
    "http://127.0.0.1:8787",
    "http://localhost:8787",
}


@app.middleware("http")
async def local_origin_and_host_guard(request: Request, call_next: Any) -> Any:
    """Lindungi server lokal dari DNS rebinding dan CSRF lintas situs."""
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host and host not in ("127.0.0.1", "localhost", "testserver"):
        return JSONResponse({"detail": "Host tidak diizinkan."}, status_code=403)

    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        origin = (request.headers.get("origin") or "").rstrip("/")
        if origin and origin not in _ALLOWED_LOCAL_ORIGINS:
            return JSONResponse({"detail": "Cross-origin request ditolak."}, status_code=403)
        referer = request.headers.get("referer") or ""
        if not origin and referer:
            ref_parsed = urlparse(referer)
            ref_origin = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
            if ref_origin not in _ALLOWED_LOCAL_ORIGINS:
                return JSONResponse({"detail": "Referer lintas situs ditolak."}, status_code=403)

    return await call_next(request)


class FetchRequest(BaseModel):
    year: int
    month: int
    platform: str
    replace_auto: bool = False


class FetchSingleRequest(BaseModel):
    year: int
    month: int
    url: str
    platform: str | None = None
    fallback_manual: bool = True


class SaveStateRequest(BaseModel):
    followers: dict[str, int]
    posts: list[PostItem]


class ExportRequest(BaseModel):
    year: int
    month: int


class ExportGSheetsRequest(BaseModel):
    year: int
    month: int
    apps_script_url: str | None = None


class LoginBrowserRequest(BaseModel):
    platform: str | None = None


class ImportMetaCsvRequest(BaseModel):
    year: int
    month: int
    csv_text: str
    platform_hint: str | None = None


_ALLOWED_DOMAINS: dict[str, tuple[str, ...]] = {
    "instagram": ("instagram.com",),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
    "x": ("x.com", "twitter.com"),
}


def _validate_period(year: int, month: int) -> None:
    if not (2020 <= year <= 2100 and 1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Periode tahun/bulan tidak valid.")


def _detect_platform(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL harus diawali http:// atau https://.")
    host = parsed.hostname.lower()
    for plat, domains in _ALLOWED_DOMAINS.items():
        if any(host == d or host.endswith(f".{d}") for d in domains):
            return plat
    raise ValueError("Domain URL tidak termasuk platform sosmed yang didukung.")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html_path = WEB_DIR / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="web/index.html belum tersedia.")
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/logo-command-center.png")
def logo_command_center() -> FileResponse:
    logo_path = WEB_DIR / "logo-command-center.png"
    if not logo_path.exists():
        raise HTTPException(status_code=404, detail="Logo belum tersedia.")
    return FileResponse(logo_path, media_type="image/png")


def _load_gsheets_config() -> dict[str, str]:
    cfg_path = DATA_DIR / "gsheets_config.json"
    url = os.environ.get("APPS_SCRIPT_URL", "").strip()
    sheet_url = os.environ.get("DUMMY_GSHEET_URL", "").strip()
    if cfg_path.exists():
        try:
            d = json.loads(cfg_path.read_text(encoding="utf-8"))
            url = d.get("apps_script_url") or url
            sheet_url = d.get("sheet_url") or sheet_url
        except Exception:
            pass
    return {"apps_script_url": url, "sheet_url": sheet_url}


def _save_gsheets_config(apps_script_url: str, sheet_url: str = "") -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cfg = _load_gsheets_config()
    if apps_script_url:
        cfg["apps_script_url"] = apps_script_url
    if sheet_url:
        cfg["sheet_url"] = sheet_url
    (DATA_DIR / "gsheets_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    gcfg = _load_gsheets_config()
    return {
        "accounts": ACCOUNTS,
        "kriteria": KRITERIA_BY_PLATFORM,
        "months": MONTH_NAMES_ID,
        "browser": check_login_status(),
        "api_status": get_api_status(),
        "gsheets": {
            "configured": bool(gcfg["apps_script_url"]),
            "apps_script_url": gcfg["apps_script_url"],
            "sheet_url": gcfg["sheet_url"],
        },
    }


@app.get("/api/browser/status")
def browser_status() -> dict[str, Any]:
    return check_login_status()


@app.post("/api/browser/login")
def browser_login(req: LoginBrowserRequest) -> dict[str, Any]:
    return open_login_window(req.platform)


@app.get("/api/state")
def get_state(year: int, month: int) -> dict[str, Any]:
    _validate_period(year, month)
    state = load_month_state(year, month)
    return {
        "state": state,
        "summary": compute_summary(state),
    }


@app.put("/api/state/{year}/{month}")
def put_state(year: int, month: int, req: SaveStateRequest) -> dict[str, Any]:
    _validate_period(year, month)
    state = load_month_state(year, month)
    state["followers"] = {k: int(v or 0) for k, v in req.followers.items()}
    state["posts"] = [p.model_dump() for p in req.posts]
    saved = save_month_state(year, month, state)
    return {
        "state": saved,
        "summary": compute_summary(saved),
    }


@app.post("/api/fetch")
async def fetch_platform(req: FetchRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    plat = req.platform.lower()
    fetch_map = {
        "youtube": fetch_youtube_month,
        "tiktok": fetch_tiktok_month,
        "instagram": fetch_instagram_month,
        "facebook": fetch_facebook_month,
        "x": fetch_x_month,
    }
    if plat not in fetch_map:
        raise HTTPException(status_code=400, detail=f"Platform tidak valid: {plat}")

    fn = fetch_map[plat]
    try:
        items, followers = await anyio.to_thread.run_sync(fn, req.year, req.month)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    state = merge_fetched_posts(
        year=req.year,
        month=req.month,
        platform=plat,
        fetched=items,
        follower_count=followers if followers > 0 else None,
        replace_auto=req.replace_auto,
    )
    return {
        "state": state,
        "summary": compute_summary(state),
        "fetched_count": len(items),
        "followers": followers,
    }


@app.post("/api/fetch-single")
async def fetch_single(req: FetchSingleRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    clean_url = normalize_url(req.url)
    if not clean_url:
        raise HTTPException(status_code=400, detail="URL tidak boleh kosong.")
    try:
        detected = _detect_platform(clean_url)
        plat = req.platform.lower() if req.platform else detected
        if plat != detected:
            raise ValueError("Platform tidak cocok dengan domain URL.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    single_map = {
        "youtube": fetch_youtube_single,
        "tiktok": fetch_tiktok_single,
        "instagram": fetch_instagram_single,
        "facebook": fetch_facebook_single,
        "x": fetch_x_single,
    }
    warning = ""
    try:
        item = await anyio.to_thread.run_sync(single_map[plat], clean_url)
    except Exception as exc:
        if not req.fallback_manual:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        warning = f"Metrik otomatis gagal ({exc}); ditambahkan sebagai input manual untuk diisi di tabel."
        item = PostItem(
            id=make_post_id(plat, clean_url),
            platform=plat,
            url=clean_url,
            published_at=f"{req.year:04d}-{req.month:02d}-01",
            title_or_caption="",
            views=0,
            likes=0,
            comments=0,
            kriteria="Agenda Harian",
            substansi="",
            source="manual",
            needs_review=True,
            note=warning,
        )

    state = merge_fetched_posts(
        year=req.year,
        month=req.month,
        platform=plat,
        fetched=[item],
        replace_auto=False,
    )
    return {
        "state": state,
        "summary": compute_summary(state),
        "item": item.model_dump(),
        "warning": warning,
    }


@app.post("/api/import-meta-csv")
def import_meta_csv(req: ImportMetaCsvRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    items = parse_meta_csv_bytes(
        req.csv_text.encode("utf-8"),
        year=req.year,
        month=req.month,
        platform_hint=req.platform_hint,
    )
    by_plat: dict[str, list[PostItem]] = {}
    for it in items:
        by_plat.setdefault(it.platform, []).append(it)

    state = load_month_state(req.year, req.month)
    for plat, plat_items in by_plat.items():
        state = merge_fetched_posts(
            year=req.year,
            month=req.month,
            platform=plat,
            fetched=plat_items,
            replace_auto=False,
        )

    dates = [it.published_at for it in items if it.published_at]
    zero_views: dict[str, dict[str, Any]] = {}
    for p in state.get("posts", []):
        plat = p.get("platform") or ""
        if plat in by_plat and int(p.get("views") or 0) == 0:
            entry = zero_views.setdefault(plat, {"count": 0, "latest_date": ""})
            entry["count"] += 1
            pub = p.get("published_at") or ""
            if pub > entry["latest_date"]:
                entry["latest_date"] = pub

    return {
        "state": state,
        "summary": compute_summary(state),
        "imported_count": len(items),
        "breakdown": {k: len(v) for k, v in by_plat.items()},
        "date_range": {"min": min(dates), "max": max(dates)} if dates else {"min": "", "max": ""},
        "remaining_zero_views": zero_views,
    }


@app.post("/api/export-gsheets")
def export_gsheets(req: ExportGSheetsRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    cfg = _load_gsheets_config()
    script_url = (req.apps_script_url or cfg["apps_script_url"] or "").strip()
    if not script_url:
        raise HTTPException(
            status_code=400,
            detail="URL Apps Script belum diisi. Ikuti panduan 1x setup Apps Script lalu tempel URL-nya.",
        )
    parsed = urlparse(script_url)
    if parsed.scheme != "https" or parsed.hostname not in ("script.google.com", "script.googleusercontent.com"):
        raise HTTPException(status_code=400, detail="URL harus berasal dari https://script.google.com/...")

    state = load_month_state(req.year, req.month)
    payload = build_clean_sheets_payload(state)
    secret = os.environ.get("APPS_SCRIPT_SECRET", "").strip()
    if secret:
        payload["secret"] = secret
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    r = urllib.request.Request(
        script_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            res_data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Gagal kirim ke Google Apps Script: {exc}") from exc

    if not res_data.get("ok"):
        raise HTTPException(status_code=500, detail=res_data.get("error") or "Apps Script mengembalikan error.")

    sheet_url = res_data.get("url") or cfg["sheet_url"]
    _save_gsheets_config(script_url, sheet_url)
    return {"ok": True, "sheet_url": sheet_url}


@app.post("/api/export-clean")
def export_clean_report(req: ExportRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    state = load_month_state(req.year, req.month)
    try:
        out_path = export_clean_sheets_xlsx(state)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "clean_path": str(out_path),
        "clean_name": out_path.name,
        "clean_download": f"/api/download/{out_path.name}",
    }


@app.post("/api/export")
def export_reports(req: ExportRequest) -> dict[str, Any]:
    _validate_period(req.year, req.month)
    state = load_month_state(req.year, req.month)
    try:
        result = export_all_excel(state)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        **result,
        "provinsi_download": f"/api/download/{result['provinsi_name']}",
        "kanwil_download": f"/api/download/{result['kanwil_name']}",
    }


@app.get("/api/download/{filename}")
def download_output(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    file_path = (OUTPUT_DIR / safe_name).resolve()
    if file_path.parent != OUTPUT_DIR.resolve() or not file_path.exists():
        raise HTTPException(status_code=404, detail="File tidak ditemukan.")
    return FileResponse(
        path=str(file_path),
        filename=safe_name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/api/open-output-folder")
def open_output_folder() -> dict[str, bool]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        subprocess.Popen(["explorer", str(OUTPUT_DIR)])
    return {"ok": True}
