"""Reference search, provenance and case access for the WYX XAS collections."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from xraydb import xray_edge

from .ingest import InputError, construct_mu
from .models import Mapping
from .pro.contracts import Dataset, Project
from .pro.projects import ProjectStore

router = APIRouter(prefix="/api/xas-library", tags=["xas-library"])
ROOT = Path(os.environ.get("WEBXAS_XAS_LIBRARY_ROOT") or Path.cwd() / "data" / "xas-library")
EXPERIMENTS = ROOT / "experiments"
THEORY = ROOT / "theory" / "deliverables"
PUBLIC_LICENSE = {"cc0", "cc01.0", "ccby4.0", "creativecommonsattribution4.0international", "mit"}
PRE = (-38, -12)
POST = (65, 90)
SCORE = (-4, 50)
GRID = np.arange(SCORE[0] * 4, SCORE[1] * 4 + 1) / 4


def manifest(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as exc:
        raise HTTPException(503, "数据清单暂不可用。") from exc


def public_license(value):
    return "".join(ch for ch in str(value).lower() if ch.isascii() and (ch.isalnum() or ch == ".")) in PUBLIC_LICENSE


def extract_fields(row, fields):
    return {key: row.get(key) for key in fields.split()}


def published_records():
    return {
        str(row["id"]): row for row in manifest(EXPERIMENTS / "manifest.json").get("records", [])
        if row.get("scope") == "product" and public_license(row.get("license")) and row.get("id")
    }


def proof_file(root, path, digest):
    if not isinstance(path, str) or not isinstance(digest, str) or len(digest) != 64:
        raise HTTPException(404, "该文件尚未开放。")
    absolute = (root / path).resolve()
    if not absolute.is_relative_to(root.resolve()) or not absolute.is_file():
        raise HTTPException(404, "没有找到登记的文件。")
    if absolute.stat().st_size > 100_000_000:
        raise HTTPException(503, "文件超出在线交付大小。")
    blob = absolute.read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise HTTPException(503, "文件完整性校验未通过。")
    return absolute, blob


def normalize(energy, signal, nominal):
    d = energy - nominal
    span = (d >= PRE[0]) & (d <= POST[1])
    if d[0] > PRE[0] or d[-1] < POST[1] or np.count_nonzero(span) < 25:
        raise InputError("该谱未覆盖固定检索能窗，需要检查吸收边、单位或扫描范围。")
    for lo, hi in (PRE, SCORE, POST):
        if np.count_nonzero((d >= lo) & (d <= hi)) < 4:
            raise InputError("固定能窗中的实测点太少。")
        left, right = np.searchsorted(d, (lo, hi), side="right")
        if np.max(np.diff(d[max(0, left - 1):right + 1])) > (3 if (lo, hi) == SCORE else 10):
            raise InputError("扫描能窗存在较大间隔，无法可靠计算谱形距离。")
    pre = (d >= PRE[0]) & (d <= PRE[1])
    slope, intercept = np.polyfit(d[pre], signal[pre], 1)
    corrected = signal - (slope * d + intercept)
    post = (d >= POST[0]) & (d <= POST[1])
    step = float(np.mean(corrected[post]))
    if step <= max(np.ptp(signal) * 1e-6, np.finfo(float).eps):
        raise InputError("没有可用于归一化的正吸收台阶。")
    return np.interp(GRID, d, corrected / step)


def read_upload(file, element, edge, mode, unit, energy_column, signal_column, i0_column):
    blob = file.file.read(2_000_001)
    if len(blob) > 2_000_000:
        raise HTTPException(413, "文件需小于 2 MB。")
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("请上传 UTF-8 文本谱。") from exc
    try:
        nominal = xray_edge(element, edge)
    except (ValueError, AttributeError):
        nominal = None
    if nominal is None:
        raise InputError("请指定有效的吸收元素和吸收边。")
    mapping = Mapping(energy=energy_column - 1, signal=signal_column - 1, reference=i0_column - 1,
                      mode=mode, energy_unit=unit)
    energy, signal, _ = construct_mu(text, mapping)
    return blob, text, mapping, nominal.energy, normalize(energy, signal, nominal.energy)


def curve_summary(row):
    return {**extract_fields(row, "id label phase element edge facility beamline mode calibration license creator source_url sha256 signal_definition phase_status source_reviewed source_record_id platform"),
            "curve_available": bool(row.get("curve_path") and row.get("curve_sha256")),
            "raw_available": bool(row.get("raw_path") and row.get("sha256"))}


def reference_curve(row):
    path, blob = proof_file(EXPERIMENTS, row.get("curve_path"), row.get("curve_sha256"))
    energy, signal, _ = construct_mu(blob.decode("utf-8-sig"), Mapping())
    return path, blob, energy, signal


@router.get("/catalog")
def catalog():
    rows = [curve_summary(row) for row in published_records().values()]
    return {"records": rows}


@router.get("/references/{record_id}/{kind}")
def reference_download(record_id: str, kind: Literal["raw", "curve"]):
    row = published_records().get(record_id)
    if not row:
        raise HTTPException(404, "没有找到开放参考谱。")
    path_key, digest_key = ("raw_path", "sha256") if kind == "raw" else ("curve_path", "curve_sha256")
    path, _ = proof_file(EXPERIMENTS, row.get(path_key), row.get(digest_key))
    return FileResponse(path, filename=path.name, headers={"X-Content-Type-Options": "nosniff", "X-Content-SHA256": row[digest_key]})


def eligible_reference(row):
    return row.get("source_reviewed") is not False and row.get("phase_status") not in {
        "unassigned", "unknown", "rejected",
    }


def spectrum_identity(normalized):
    return tuple(np.round(normalized, 8))


@router.post("/match")
def match(file: UploadFile = File(), element: str = Form(min_length=1, max_length=2), edge: str = Form("K", max_length=2),
          unit: Literal["eV", "keV"] = Form("eV"), mode: Literal["mu", "transmission", "fluorescence"] = Form("mu"),
          reference_mode: str = Form("", max_length=30), exclude_facility: str = Form("", max_length=40),
          energy_column: int = Form(1, ge=1, le=64),
          signal_column: int = Form(2, ge=1, le=64), i0_column: int = Form(3, ge=1, le=64)):
    blob, _, _, nominal, sample = read_upload(file, element, edge, mode, unit, energy_column, signal_column, i0_column)
    scores = []
    excluded = 0
    compared = set()
    sample_identity = spectrum_identity(sample)
    sample_digest = hashlib.sha256(blob).hexdigest()
    self_matches = 0
    for row in published_records().values():
        if row.get("element") != element or row.get("edge") != edge or not row.get("curve_path"):
            continue
        if reference_mode and reference_mode.lower() not in str(row.get("mode") or "").lower():
            continue
        if exclude_facility and exclude_facility.casefold() == str(row.get("facility") or "").casefold():
            continue
        if not eligible_reference(row):
            continue
        try:
            _, _, e, mu = reference_curve(row)
            trace = normalize(e, mu, nominal)
        except (InputError, HTTPException, UnicodeError):
            excluded += 1
            continue
        identity = spectrum_identity(trace)
        if sample_digest in (row.get("sha256"), row.get("curve_sha256")) or identity == sample_identity:
            self_matches += 1
            continue
        if identity in compared:
            continue
        compared.add(identity)
        residual = sample - trace
        scores.append((float(np.sqrt(np.mean(residual ** 2))), str(row["id"]), row, trace, residual))
    scores.sort(key=lambda value: (value[0], value[1]))
    return {"energy": (GRID + nominal).tolist(), "sample": sample.tolist(),
            "compared": len(scores), "excluded": excluded, "self_matches": self_matches, "nominal_eV": nominal,
            "windows_eV_from_nominal": {"baseline": PRE, "normalization": POST, "score": SCORE},
            "matches": [{**curve_summary(row), "rmse": rmse, "curve": trace.tolist(), "residual": residual.tolist()}
                        for rmse, _, row, trace, residual in scores[:12]]}


@router.post("/open", status_code=201)
def open_workbench(file: UploadFile = File(), element: str = Form(min_length=1, max_length=2), edge: str = Form("K", max_length=2),
                   unit: Literal["eV", "keV"] = Form("eV"), mode: Literal["mu", "transmission", "fluorescence"] = Form("mu"),
                   energy_column: int = Form(1, ge=1, le=64), signal_column: int = Form(2, ge=1, le=64),
                   i0_column: int = Form(3, ge=1, le=64), reference_ids: list[str] = Form()):
    if not 1 <= len(reference_ids) <= 6 or len(reference_ids) != len(set(reference_ids)):
        raise InputError("请选择 1–6 条不同的参考谱。")
    blob, text, mapping, nominal, sample = read_upload(file, element, edge, mode, unit, energy_column, signal_column, i0_column)
    sample_identity = spectrum_identity(sample)
    sample_digest = hashlib.sha256(blob).hexdigest()
    records = published_records()
    sources = []
    identities = set()
    for key in reference_ids:
        row = records.get(key)
        if not row or row.get("element") != element or row.get("edge") != edge:
            raise InputError("参考谱与样品的元素或吸收边不一致。")
        if not eligible_reference(row):
            raise InputError("所选记录的来源或样品身份尚未确认。")
        path, payload, energy, signal = reference_curve(row)
        identity = spectrum_identity(normalize(energy, signal, nominal))
        if sample_digest in (row.get("sha256"), row.get("curve_sha256")) or identity == sample_identity:
            raise InputError("所选参考谱与上传样品为同一条谱。")
        if identity in identities:
            raise InputError("所选参考谱含有同一条谱的重复记录。")
        identities.add(identity)
        sources.append((row, path, payload))
    store = ProjectStore()
    reference_keys = []
    with TemporaryDirectory(prefix=".reference-search-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title=f"{element} {edge} 边 · 参考谱分析")
        name = Path((file.filename or "sample.dat").replace("\\", "/")).name[:200] or "sample.dat"
        project.datasets.append(Dataset(
            id="sample", filename=name, raw_file=local.put_asset(project.id, blob, name), raw_text=text,
            mapping=mapping, element=element, edge=edge,
            metadata={"mapping_confirmed": True, "data_kind": "experimental"},
        ))
        for row, path, payload in sources:
            key = "ds_" + uuid4().hex
            reference_keys.append(key)
            source = curve_summary(row)
            source["curve_sha256"] = row["curve_sha256"]
            project.datasets.append(Dataset(
                id=key, filename=path.name, raw_file=local.put_asset(project.id, payload, path.name),
                raw_text=payload.decode("utf-8-sig"), mapping=Mapping(), element=element, edge=edge,
                metadata={"mapping_confirmed": True, "data_kind": "experimental", "knowledge_source": source,
                          "display_name": row.get("label") or row.get("phase") or row["id"]},
            ))
        project.metadata["xas_library"] = {"url": "/database", "references": reference_ids}
        project.metadata["demo_starter"] = {"id": "xas-library", "recipe": {
            "intent": {"task": "xanes", "dataset_ids": ["sample"], "reference_ids": reference_keys,
                       "requested_operations": ["lcf"], "conditions": {}},
            "style": {}, "figure_families": ["F09"], "presentation": "individual",
            "difference_pair": None, "difference_datasets": [],
        }}
        project = local.save(project)
        os.rename(local.folder(project.id), store.folder(project.id))
    return {"project_id": project.id, "url": f"/auto?project={project.id}"}


def theory_cases():
    return {row["id"]: row for row in manifest(THEORY / "theory-catalog.json").get("cases", [])
            if row.get("id")}


@router.get("/theory")
def theory_catalog():
    cases = []
    for row in theory_cases().values():
        item = extract_fields(row, "id label element edge lucida_phase_id engines evaluation")
        item["structure"] = extract_fields(row.get("structure") or {}, "source_url license space_group absorber_sites")
        item["engines"] = [extract_fields(engine, "id status elapsed_s peak_rss_mib points") for engine in item["engines"] or []]
        item["downloads"] = sorted((row.get("public_assets") or {}).keys())
        cases.append(item)
    return {"cases": cases}


@router.get("/theory/{case_id}/{asset_id}")
def theory_asset(case_id: str, asset_id: str):
    row = theory_cases().get(case_id, {})
    asset = (row.get("public_assets") or {}).get(asset_id, {})
    path, _ = proof_file(THEORY, asset.get("path"), asset.get("sha256"))
    return FileResponse(path, filename=path.name, headers={"X-Content-Type-Options": "nosniff", "X-Content-SHA256": asset["sha256"]})


@router.get("/iron-weighed")
def iron_weighed():
    path = Path(__file__).parent / "knowledge" / "cases" / "xas-library-iron-weighed.json"
    return manifest(path)
