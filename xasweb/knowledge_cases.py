"""Reviewed, versioned knowledge examples backed by bundled public measurements."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "iron-oxide"
CASE_ID = "iron-oxide"
PAGE = "/knowledge/cases/iron-oxide"
INDEX_ID = "case-iron-oxide-reference"
ARTICLE = "guide-G13"
Branch = Literal["paired", "mdr"]
REFERENCES = {"paired": ["paired_h", "paired_m"], "mdr": ["mdr_h", "mdr_m"]}
SETTINGS = dict(pre1=-55, pre2=-20, norm1=150, norm2=360, nnorm=2)
FIT_OPTIONS = {"window_eV": [7102.0, 7432.0], "objective": "absorption",
               "normalization_ordinate": "flat", "sum_to_one": True}
NOTES = {
    "paired": "同批胶带透射端元，目标为作者已称量的两相样品。本次在公开实验条件下复算。",
    "mdr": "同为 Fe K 边透射谱。此分支仅作跨源压力测试，尚无共同绝对能标、分辨率及制样的转移证据。",
}
TITLES = {"paired": "铁氧化物称量对照 · 同批标准", "mdr": "铁氧化物称量对照 · 跨源压力测试"}


@lru_cache(maxsize=1)
def manifest():
    return json.loads((ROOT / "manifest.json").read_bytes())


def verified_file(name, record):
    path = ROOT / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise HTTPException(503, "专题资源的完整性校验未通过。")
    return path


@lru_cache(maxsize=1)
def case_data():
    return json.loads(verified_file("case.json", manifest()["public"]["case.json"]).read_bytes())


def topic_link():
    return {"id": INDEX_ID, "title": case_data()["topic"]["title"], "url": PAGE}


def index_entry():
    data = case_data()
    indexed_sources = [
        {"id": row["id"], "title": row["title"], "url": row["url"], "locator": row["locator"],
         "read_scope": "仅用于解释已核对的材料和本案例。", "access": row["license"], "checked_at": "2026-11-26"}
        for row in data["source_records"]
    ]
    return {
        **topic_link(), "kind": "case", "kind_label": "实测案例",
        "subtype": "参考谱适用性", "topics": ["xanes", "measurement"],
        "summary": "查阅铁氧化物跨光源参考谱，用称量与 XRD 盲样复核 XANES 线性组分拟合（LCF）。",
        "authors": "WebXAS · 据 Praetz 等与 NIMS/JASRI 公开数据", "year": 2026,
        "read_status_label": "可复算", "aliases": [*data["topic"]["aliases"], "铁氧化物参考谱库", "跨光源参考谱库", "磁赤铁矿", "Fe-foil registration", "铁箔能标配准"],
        "sources": indexed_sources,
        "sections": [{
            "id": "reference-applicability", "title": "参考谱适用性与结果复核",
            "paragraphs": ["同一胶带混合样的校正称量值为 31.8 wt%。固定窗口并更换参考组，可观察到截然不同的质量换算。",
                           "条目包含论文原页、原始记录、软件处理和跨机构压力测试。只有在本研究条件下才能解释案例结论。",
                            "参考谱库记录 Fe K 边样品、线站、测量模式、Fe 箔检查与许可，并提供三组固定配方复算。"],
            "bullets": ["核查元素与吸收边、能标、分辨率、制样和参考覆盖。", "用独立测量检验是否可以报告定量。"],
            "citations": [{"title": row["title"], "url": row["url"], "source_id": row["id"], "locator": row["locator"]}
                          for row in indexed_sources[:4]]
        }],
    }


def parameters(row):
    from .models import Parameters

    return Parameters(e0=row["e0_eV"], **SETTINGS)


def intent_for(branch):
    return {"task": "xanes", "dataset_ids": ["sample"], "reference_ids": REFERENCES[branch].copy(),
            "requested_operations": ["lcf"], "use_existing_processing": True,
            "conditions": {"reference_applicability_confirmed": True,
                           "reference_applicability_note": NOTES[branch]},
            "lcf": dict(FIT_OPTIONS)}


def link_context(branch):
    request_url = f"{PAGE}?branch={branch}"
    return {"case_id": CASE_ID, "revision": manifest()["revision"], "branch": branch,
            "url": request_url + "#results", "rule_url": request_url + "#rule-applicability",
            "article_url": request_url + "#read"}


def context_for_workflow(project, intent, processing, lcf_results):
    """Make a new immutable link only for a known, explicitly launched example."""
    from .models import Mapping

    origin = project.metadata.get("knowledge_context")
    if not isinstance(origin, dict) or origin.get("case_id") != CASE_ID:
        return None
    branch = origin.get("branch")
    if (not isinstance(branch, str) or branch not in REFERENCES
            or origin.get("revision") != manifest()["revision"]):
        return None

    keys = ["sample", *REFERENCES[branch]]
    assets = manifest()["inputs"]
    current = {d.id: d for d in project.datasets}
    locked_options = all(intent.lcf.get(key) == value for key, value in FIT_OPTIONS.items())
    matching = (
        intent.task == "xanes" and intent.requested_operations == ["lcf"]
        and intent.dataset_ids == ["sample"] and intent.reference_ids == REFERENCES[branch]
        and locked_options and not (set(intent.lcf) - FIT_OPTIONS.keys())
        and intent.use_existing_processing and not intent.processing_overrides and not intent.calibration_ids
        and not intent.series and len(lcf_results) == 1
        and all(
            key in current and key in processing and current[key].raw_file.sha256 == assets[key]["sha256"]
            and current[key].mapping == Mapping(mode=assets[key]["mode"])
            and (current[key].element, current[key].edge) == ("Fe", "K")
            and processing[key].parameters == parameters(assets[key])
            and processing[key].calibration_id is None
            for key in keys
        )
    )
    if matching:
        baseline = case_data()["runs"][branch]
        output = lcf_results[0]
        tolerance = case_data()["acceptance"]["absolute_tolerances"]["coefficient_abs"]
        matching = abs(output["coefficients"][0] - baseline["hematite_coefficient"]) <= tolerance
    return {**link_context(branch), "matches_recipe": matching}


@router.get("/api/knowledge/cases/iron-oxide")
def read_case():
    return case_data()


@router.get("/api/knowledge/cases/iron-oxide/assets/{filename}")
def case_asset(filename: str):
    record = manifest()["public"].get(filename)
    if record is None:
        raise HTTPException(404, "未找到已登记的专题资源。")
    path = verified_file(filename, record)
    return FileResponse(path, media_type=record["media_type"], headers={
        "X-Content-SHA256": record["sha256"], "X-Content-Type-Options": "nosniff",
    })


@router.post("/api/knowledge/cases/iron-oxide/{branch}/open", status_code=201)
def open_example(branch: Branch):
    from .models import Mapping
    from .pro.contracts import Dataset, Project
    from .pro.preprocessing import process_dataset
    from .pro.projects import ProjectStore

    store = ProjectStore()
    case = case_data()
    listed = manifest()["inputs"]
    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        isolated = ProjectStore(staging)
        project = Project(title=TITLES[branch])
        for key in ["sample", *REFERENCES[branch]]:
            record = listed[key]
            source = case["sources"][record["source"]]
            payload = verified_file(record["filename"], record).read_bytes()
            asset = isolated.put_asset(project.id, payload, record["filename"])
            project.datasets.append(Dataset(
                id=key, filename=record["filename"], raw_file=asset, kind="mu", element="Fe", edge="K",
                mapping=Mapping(mode=record["mode"]),
                metadata={"mapping_confirmed": True, "display_name": record["label"],
                          "knowledge_source": {"doi": source["doi"], "license": "CC BY 4.0",
                                               "column": record["column"], "member": source.get("member"),
                                               "study_revision": manifest()["revision"]}},
            ))
        project.metadata = {"knowledge_context": link_context(branch), "demo_starter": {
            "id": "lcf", "recipe": {"intent": intent_for(branch), "style": {},
                                   "figure_families": ["F09"], "presentation": "individual",
                                   "difference_pair": None, "difference_datasets": []}
        }}
        project = isolated.save(project)
        project.processing.extend(
            process_dataset(isolated, project.id, d.id, parameters(listed[d.id]), normalization_only=True)
            for d in project.datasets
        )
        project = isolated.save(project, expected_revision=project.revision)
        os.rename(isolated.folder(project.id), store.folder(project.id))
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
