"""Fe K-edge reference records and the frozen Hu paired replay."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from . import knowledge_iron_blind as chen
from . import knowledge_iron_scored as hu

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "iron-reference-library"
PAGE = "/knowledge/cases/iron-oxide"
API = "/api/knowledge/cases/iron-oxide/reference-library"
CASE_ID = "iron-reference-library"
REVISION = "20261126.1"
Group = Literal["same-study", "bsrf", "kek"]
GROUPS = {
    "same-study": {"label": "同研究参考 · Hu", "scope": "五条参考出自同一研究工作表，实验批次未能逐条核实。"},
    "bsrf": {"label": "跨来源 · BSRF 1W1B", "scope": "以 Chen 归档中北京同步辐射装置 1W1B 的磁铁矿替换 R03。"},
    "kek": {"label": "跨来源 · KEK PF BL-12C", "scope": "以 Chen 归档中日本 Photon Factory BL-12C 的磁铁矿替换 R03。"},
}
CHEN_LINES = {"bsrf": "BSRF_1W1B", "kek": "KEK_PF_12C"}


def replay_records(target, group):
    source = hu.inputs()
    if target not in source["targets"]:
        raise HTTPException(404, "未找到登记的盲样。")
    records = {target: source["targets"][target], **source["references"]}
    if group in CHEN_LINES:
        chen_source = chen.inputs()
        line = CHEN_LINES[group]
        records["R03"] = {
            **chen_source["references"][line]["Mt"],
            "name": "磁铁矿 · " + line,
            "provenance": {"dataset_doi": chen_source["dataset_doi"], "license": chen_source["license"],
                           "signal": "published normalized Fe K-edge absorption",
                           "locator": line + "-Mt; author archive"},
        }
    return records


def replay_context(target, group):
    base = PAGE + "?" + urlencode({"reference-sample": target, "reference-group": group})
    return {"case_id": CASE_ID, "revision": REVISION, "branch": group, "dataset": target,
            "url": base + "#references", "rule_url": base + "#reference-method",
            "article_url": base + "#reference-sources"}


def replay_intent(target, group):
    intent = hu.fit_intent(target)
    intent["conditions"]["reference_applicability_note"] = GROUPS[group]["scope"] + (
        " 固定原能轴和相同窗口，仅作参考谱转移复核。未证实共同能标、信号口径及分辨率；系数限于该次谱形拟合。"
    )
    return intent


def create_project(store, target, group):
    records = replay_records(target, group)

    def read_input(record):
        return chen.input_bytes(record) if "provenance" in record else hu.input_bytes(record)

    return hu.create_replay_project(store, f"铁氧化物参考谱 · {target} · {GROUPS[group]['label']}",
                                    records, hu.inputs(), read_input, replay_context(target, group),
                                    replay_intent(target, group))


def context_for_workflow(project, intent, processing, results):
    origin = project.metadata.get("knowledge_context", {})
    if origin.get("case_id") != CASE_ID or origin.get("revision") != REVISION:
        return None
    target, group = origin.get("dataset"), origin.get("branch")
    if not isinstance(target, str) or target not in hu.inputs()["targets"] or group not in GROUPS:
        return None
    records = replay_records(target, group)
    return {**replay_context(target, group),
            "matches_recipe": hu.matches_recipe(project, intent, processing, results, target, records)}


@lru_cache(maxsize=1)
def manifest():
    return json.loads((ROOT / "manifest.json").read_bytes())


def checked_asset(filename):
    record = manifest().get(filename)
    if record is None:
        raise HTTPException(404, "未找到登记的参考谱库文件。")
    path = ROOT / filename
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise HTTPException(503, "参考谱库文件未通过完整性校验。")
    return path, record


@router.get(API)
def read_library():
    path, _ = checked_asset("library.json")
    return json.loads(path.read_bytes())


@router.get(API + "/assets/{filename}")
def download_asset(filename: str):
    path, record = checked_asset(filename)
    return FileResponse(path, media_type=record["media_type"], filename=filename,
                        content_disposition_type="inline" if filename.endswith(".png") else "attachment",
                        headers={"X-Content-SHA256": record["sha256"], "X-Content-Type-Options": "nosniff"})


@router.post(API + "/{target}/open", status_code=201)
def open_case(target: str, group: Group = "same-study"):
    from .pro.projects import ProjectStore

    project = create_project(ProjectStore(), target, group)
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
