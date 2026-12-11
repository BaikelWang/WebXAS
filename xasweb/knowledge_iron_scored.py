"""Blind held-out XANES compared with independently indexed powder XRD positives."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .knowledge_iron_blind import audited_absorption_revision

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "iron-scored"
PAGE = "/knowledge/cases/iron-oxide"
CASE_ID = "iron-scored"
REVISION = "20261126.1"
REFERENCES = ("R01", "R02", "R03", "R04", "R05")
OPTIONS = {"window_eV": [7102.0, 7192.0], "objective": "absorption",
           "normalization_ordinate": "norm", "sum_to_one": True}
NOTE = "共用同一来源的 Fe K 边吸收谱工作表，保留公布能标和吸收强度。仅作候选相筛查，有独立粉末 XRD 的阳性相用于盲测计分。"


@lru_cache(maxsize=1)
def inputs():
    return json.loads((ROOT / "inputs.json").read_bytes())


def input_bytes(record):
    payload = (ROOT / record["file"]).read_bytes()
    if sha256(payload).hexdigest() != record["sha256"]:
        raise HTTPException(503, "第三批盲测输入未通过完整性校验。")
    return payload


def context(target):
    base = PAGE + "?batch3-sample=" + target
    return {"case_id": CASE_ID, "revision": REVISION, "branch": "xrd-positive", "dataset": target,
            "url": base + "#blind-batch3", "rule_url": base + "#blind-batch3-method",
            "article_url": base + "#blind-batch3-sources"}


def fit_intent(target):
    return {"task": "xanes", "dataset_ids": [target], "reference_ids": list(REFERENCES),
            "requested_operations": ["lcf"], "use_existing_processing": True,
            "conditions": {"reference_applicability_confirmed": True, "reference_applicability_note": NOTE},
            "lcf": dict(OPTIONS)}


def context_for_workflow(project, intent, processing, results):
    origin = project.metadata.get("knowledge_context")
    target = origin.get("dataset")
    source = inputs()
    if (not isinstance(target, str) or target not in source["targets"] or origin.get("revision") != REVISION
            or origin.get("branch") != "xrd-positive"):
        return None
    records = {target: source["targets"][target], **source["references"]}
    matched = matches_recipe(project, intent, processing, results, target, records)
    return {**context(target), "matches_recipe": matched}


def matches_recipe(project, intent, processing, results, target, records):
    from .models import Mapping

    by_id = {d.id: d for d in project.datasets}
    return (
        intent.task == "xanes" and intent.requested_operations == ["lcf"] and intent.dataset_ids == [target]
        and intent.reference_ids == list(REFERENCES) and intent.lcf == OPTIONS and intent.use_existing_processing
        and not intent.processing_overrides and not intent.calibration_ids and not intent.series
        and len(results) == 1
        and all(key in by_id and key in processing and by_id[key].raw_file.sha256 == record["sha256"]
                and by_id[key].mapping == Mapping(mode="mu") and (by_id[key].element, by_id[key].edge) == ("Fe", "K")
                and processing[key].metadata.get("audited_normalized_source") == record["sha256"]
                and processing[key].calibration_id is None for key, record in records.items())
    )


def create_project(store, target):
    source = inputs()
    if target not in source["targets"]:
        raise HTTPException(404, "找不到该盲样。")
    records = {target: source["targets"][target], **source["references"]}
    return create_replay_project(store, f"铁氧化物 · 第三批 XRD 对照 · {target}", records,
                                 source, input_bytes, context(target), fit_intent(target))


def create_replay_project(store, title, records, source, read_input, origin, intent):
    from .models import Mapping
    from .pro.contracts import Dataset, Project
    from .pro.projects import ProjectStore

    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title=title)
        revisions = []
        for key, record in records.items():
            name = record["file"]
            payload = read_input(record)
            provenance = record.get("provenance", source)
            asset = local.put_asset(project.id, payload, name)
            dataset = Dataset(
                id=key, filename=name, raw_file=asset, kind="mu", element="Fe", edge="K",
                mapping=Mapping(mode="mu"), metadata={
                    "mapping_confirmed": True, "data_kind": "experimental", "display_name": record.get("name", key),
                    "import_processing_state": "normalized",
                    "knowledge_source": {"doi": provenance["dataset_doi"], "license": provenance["license"],
                                         "signal": provenance.get("signal", "published Fe K-edge absorption, arbitrary units"),
                                         "locator": provenance.get("locator", "source spreadsheet, Fig. S8"),
                                         "study_revision": origin["revision"]},
                },
            )
            project.datasets.append(dataset)
            revisions.append(audited_absorption_revision(local, project.id, key, record, dataset, payload, provenance))
        project.processing = revisions
        project.metadata = {"knowledge_context": origin, "demo_starter": {
            "id": origin["case_id"], "recipe": {"intent": intent, "style": {},
                 "figure_families": ["F09"], "presentation": "individual", "difference_pair": None, "difference_datasets": []},
        }}
        project = local.save(project)
        os.rename(local.folder(project.id), store.folder(project.id))
    return project


@router.get("/api/knowledge/cases/iron-oxide/blind-batch3")
def read_case():
    return json.loads((ROOT / "comparison.json").read_bytes())


@router.get("/api/knowledge/cases/iron-oxide/blind-batch3/download/{filename}")
def download(filename: str):
    media = {"blind-batch3.csv": "text/csv", "blind-batch3-evidence.zip": "application/zip",
             "blind-batch3-xrd.png": "image/png", "blind-batch3-fit.png": "image/png"}
    if filename not in media:
        raise HTTPException(404, "未找到已登记的第三批盲测文件。")
    return FileResponse(ROOT / filename, media_type=media[filename], filename=filename,
                        content_disposition_type="inline" if filename.endswith(".png") else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/api/knowledge/cases/iron-oxide/blind-batch3/{target}/open", status_code=201)
def open_case(target: str):
    from .pro.projects import ProjectStore

    project = create_project(ProjectStore(), target)
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
