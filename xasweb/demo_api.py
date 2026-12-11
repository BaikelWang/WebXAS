"""Measured examples installed as immutable, verified project snapshots."""
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from PIL import Image

from .pro.projects import ProjectStore

router = APIRouter(prefix="/api/demos", tags=["demos"])
STATIC = Path(__file__).with_name("static")
PUBLIC_FIELDS = ("id", "title", "sample", "kind", "capabilities", "summary", "metric", "scope",
                 "steps", "verify", "method_anchor", "sources")
ORDER = ("znse", "difference", "preedge", "lcf", "wavelet", "joint", "series", "decomposition")


def library_root():
    path = os.environ.get("WEBXAS_DEMO_ROOT")
    return Path(path).resolve() if path else None


def catalog():
    root = library_root()
    if not root or not (root / "catalog.json").is_file():
        return {}
    data = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    return {row["id"]: row for row in data["cases"]}


def get_record(demo_id):
    record = catalog().get(demo_id)
    if not record or demo_id not in ORDER:
        raise HTTPException(404, "此示例尚未安装。")
    return record


def asset_path(record, kind):
    root = library_root()
    path = (root / record[kind]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(503, "示例文件暂不可用。")
    return path


def checked_asset(record, kind):
    data = asset_path(record, kind).read_bytes()
    if sha256(data).hexdigest() != record[kind + "_sha256"]:
        raise HTTPException(503, "示例文件校验失败，请联系维护者。")
    return data


@lru_cache(maxsize=1)
def reviewed():
    data = json.loads((STATIC / "demo-evidence.json").read_text(encoding="utf-8"))
    return {row["id"]: {k: row[k] for k in PUBLIC_FIELDS} for row in data["cases"]}


def describe(record):
    result = reviewed()[record["id"]].copy()
    for key in ("figure_count", "dataset_count", "figure_families", "preview_panel"):
        result[key] = record[key]
    return result


@router.get("")
def index():
    installed = catalog()
    return {"cases": [describe(installed[key]) for key in ORDER if key in installed]}


@lru_cache(maxsize=24)
def thumbnail(blob_hash, path, modified):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != blob_hash:
        raise HTTPException(503, "图件校验失败。")
    with Image.open(BytesIO(raw)) as img:
        img.thumbnail((750, 390), Image.Resampling.LANCZOS)
        out = BytesIO()
        img.convert("RGB").save(out, "WEBP", quality=90, method=3)
    return out.getvalue()


@router.get("/{demo_id}/preview")
def preview(demo_id: str):
    record = get_record(demo_id)
    path = asset_path(record, "preview")
    return Response(thumbnail(record["preview_sha256"], path, path.stat().st_mtime_ns),
                    media_type="image/webp", headers={"Cache-Control": "public, max-age=300"})


@lru_cache(maxsize=16)
def panels(path, expected_hash, modified):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_hash:
        raise HTTPException(503, "示例交付包校验失败。")
    with ZipFile(BytesIO(raw)) as z:
        manifest = json.loads(z.read("manifest.json"))
    result = []
    for fig in manifest["figures"]:
        filenames = [*fig.get("formats", []), *fig.get("data_files", [])]
        files = {}
        for name in filenames:
            suffix = name.rsplit(".", 1)[-1]
            if suffix in ("png", "csv", "pdf", "npz") and suffix not in files and name in manifest["files"]:
                files[suffix] = (name, manifest["files"][name]["sha256"])
        result.append({"id": fig["id"], "title": fig["title"], "files": files})
    return result


def figure_records(record):
    path = asset_path(record, "delivery")
    return panels(path, record["delivery_sha256"], path.stat().st_mtime_ns)


@router.get("/{demo_id}")
def case(demo_id: str):
    record = get_record(demo_id)
    out = describe(record)
    out["panels"] = [{"id": p["id"], "title": p["title"], "formats": list(p["files"])}
                     for p in figure_records(record)]
    return out


@router.get("/{demo_id}/panels/{panel_id}/{fmt}")
def panel_file(demo_id: str, panel_id: str, fmt: str, download: bool = False):
    record = get_record(demo_id)
    item = next((p for p in figure_records(record) if p["id"] == panel_id), None)
    if not item or fmt not in item["files"]:
        raise HTTPException(404, "图件或格式不存在。")
    name, digest = item["files"][fmt]
    with ZipFile(asset_path(record, "delivery")) as z:
        raw = z.read(name)
    if sha256(raw).hexdigest() != digest:
        raise HTTPException(503, "图件校验失败。")
    headers = {"Cache-Control": "private, max-age=120"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{demo_id}-{panel_id}.{fmt}"'
    mime = {"png": "image/png", "pdf": "application/pdf", "csv": "text/csv", "npz": "application/octet-stream"}
    return Response(raw, media_type=mime[fmt], headers=headers)


@router.get("/{demo_id}/archive")
def download_project(demo_id: str):
    record = get_record(demo_id)
    return Response(checked_asset(record, "archive"), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{demo_id}.webxas.zip"'})


@router.post("/{demo_id}/open", status_code=201)
def open_copy(demo_id: str):
    record = get_record(demo_id)
    store = ProjectStore()
    project = store.import_archive(checked_asset(record, "archive"))
    project.metadata["demo_template"] = {"id": demo_id, "archive_sha256": record["archive_sha256"]}
    project = store.save(project, expected_revision=project.revision)
    return {"project_id": project.id, "workflow_id": record["workflow_id"], "delivery_id": record["delivery_id"],
            "url": f"/auto?project={project.id}"}
