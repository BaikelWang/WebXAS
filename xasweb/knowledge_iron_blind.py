"""Reviewed, externally normalized Fe K-edge spectra for a blinded comparison."""
from __future__ import annotations

import hashlib
import io
import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "iron-blind"
REVISION = "20261126.1"
CASE_ID = "iron-blind"
PAGE = "/knowledge/cases/iron-oxide"
GROUPS = ("BSRF_1W1B", "KEK_PF_12C")
ReferenceSet = Literal["BSRF_1W1B", "KEK_PF_12C"]
PHASES = ("Fh", "Gt", "Lp", "Mt")
EDGE_ANCHOR_EV = 7112.0
FIT_OPTIONS = {"window_eV": [7102.0, 7192.0], "objective": "absorption",
               "normalization_ordinate": "norm", "sum_to_one": True}
NOTES = {
    GROUPS[0]: "同研究、同线站 Fe K 边，直接使用原作者已归一化谱。仅检验预登记的磁铁矿光谱筛查，系数带有参考限定。",
    GROUPS[1]: "同研究、不同线站 Fe K 边，同样使用作者已归一化谱。作为跨线站压力对照，独立评估参考转移。",
}


@lru_cache(maxsize=1)
def inputs():
    return json.loads((ROOT / "inputs.json").read_bytes())


def input_bytes(record):
    payload = (ROOT / record["file"]).read_bytes()
    if hashlib.sha256(payload).hexdigest() != record["sha256"]:
        raise HTTPException(503, "盲测输入文件完整性校验未通过。")
    return payload


def context(target, group):
    base = PAGE + "?sample=" + target + "&reference=" + group
    return {"case_id": CASE_ID, "revision": REVISION, "branch": group, "dataset": target,
            "url": base + "#blind", "rule_url": base + "#blind-method", "article_url": base + "#blind-sources"}


def fit_intent(target, group):
    return {"task": "xanes", "dataset_ids": [target], "reference_ids": list(PHASES),
            "requested_operations": ["lcf"], "use_existing_processing": True,
            "conditions": {"reference_applicability_confirmed": True, "reference_applicability_note": NOTES[group]},
            "lcf": dict(FIT_OPTIONS)}


def context_for_workflow(project, intent, processing, results):
    from .models import Mapping

    origin = project.metadata.get("knowledge_context")
    if origin.get("case_id") != CASE_ID or origin.get("revision") != REVISION:
        return None
    target, group = origin.get("dataset"), origin.get("branch")
    if not isinstance(target, str) or target not in inputs()["targets"] or group not in GROUPS:
        return None
    records = {target: inputs()["targets"][target], **inputs()["references"][group]}
    by_id = {dataset.id: dataset for dataset in project.datasets}
    matches = (
        intent.task == "xanes" and intent.requested_operations == ["lcf"]
        and intent.dataset_ids == [target] and intent.reference_ids == list(PHASES)
        and intent.lcf == FIT_OPTIONS and intent.use_existing_processing
        and not intent.processing_overrides and not intent.calibration_ids and not intent.series
        and len(results) == 1
        and all(
            key in by_id and key in processing and by_id[key].raw_file.sha256 == record["sha256"]
            and by_id[key].mapping == Mapping(mode="mu")
            and (by_id[key].kind, by_id[key].element, by_id[key].edge) == ("mu", "Fe", "K")
            and processing[key].metadata.get("audited_normalized_source") == record["sha256"]
            and processing[key].calibration_id is None
            for key, record in records.items()
        )
    )
    return {**context(target, group), "matches_recipe": matches}


def audited_absorption_revision(store, project_id, key, record, dataset, raw, provenance):
    import numpy as np

    from .models import Mapping, Parameters
    from .pro.contracts import ProcessingRevision
    from .pro.preprocessing import save_array

    energy, absorption = np.loadtxt(io.BytesIO(raw), unpack=True,
                                   delimiter=record.get("delimiter"), skiprows=record.get("header_rows", 0))
    if len(energy) != record["points"] or np.any(np.diff(energy) <= 0):
        raise HTTPException(503, "归档能量网格与源记录不一致。")
    return ProcessingRevision(
        id=f"audited_{key}", dataset_id=key, input_revision=0, parameters=Parameters(e0=EDGE_ANCHOR_EV),
        arrays={"energy": save_array(store, project_id, energy), "norm": save_array(store, project_id, absorption)},
        resolved_calls=[{"operation": "published_normalized_spectrum_import",
                         "arguments": {"dataset_doi": provenance["dataset_doi"], "sha256": record["sha256"],
                                       "normalization": "as published", "energy_shift_eV": 0,
                                       "edge_anchor_eV": EDGE_ANCHOR_EV,
                                       "edge_anchor_scope": "nominal Fe K diagnostic anchor; not source normalization E0"}}],
        metadata={"source_sha256": dataset.raw_file.sha256, "audited_normalized_source": dataset.raw_file.sha256,
                  "input_mapping": Mapping(mode="mu").model_dump(mode="json"), "input_kind": "mu",
                  "input_kweight": 0, "quantitative_eligible": False},
        warnings=["保留作者处理后的吸收数组。7112 eV 为描述性近边锚点，沿用归档的归一化口径和能量轴。"],
    )


def create_project(store, target, group):
    from .models import Mapping
    from .pro.contracts import Dataset, Project
    from .pro.projects import ProjectStore

    source = inputs()
    if target not in source["targets"]:
        raise HTTPException(404, "找不到该盲测样品。")
    records = {target: source["targets"][target], **source["references"][group]}
    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        isolated = ProjectStore(staging)
        project = Project(title=f"铁氧化物独立盲测 · {target} · {group}")
        revisions = []
        for key, record in records.items():
            filename = record["file"]
            raw = input_bytes(record)
            asset = isolated.put_asset(project.id, raw, filename)
            project.datasets.append(Dataset(
                id=key, filename=filename, raw_file=asset, kind="mu", element="Fe", edge="K",
                mapping=Mapping(mode="mu"), metadata={
                    "mapping_confirmed": True, "display_name": record.get("phase", target),
                    "import_processing_state": "normalized",
                    "knowledge_source": {"doi": source["dataset_doi"], "license": "CC BY 4.0",
                                         "beamline": record.get("beamline", group), "study_revision": REVISION},
                },
            ))
            revisions.append(audited_absorption_revision(isolated, project.id, key, record, project.datasets[-1], raw, source))
        project.processing = revisions
        project.metadata = {"knowledge_context": context(target, group), "demo_starter": {
            "id": "iron-blind", "recipe": {"intent": fit_intent(target, group), "style": {},
                                          "figure_families": ["F09"], "presentation": "individual",
                                          "difference_pair": None, "difference_datasets": []},
        }}
        project = isolated.save(project)
        os.rename(isolated.folder(project.id), store.folder(project.id))
    return project


@router.get("/api/knowledge/cases/iron-oxide/blind")
def read_blind_case():
    return json.loads((ROOT / "comparison.json").read_bytes())


@router.get("/api/knowledge/cases/iron-oxide/blind/download/{filename}")
def download_blind_case(filename: str):
    media = {"blind-comparison.csv": "text/csv", "blind-evidence.zip": "application/zip",
             "reference-envelope.png": "image/png"}
    if filename not in media:
        raise HTTPException(404, "未找到已登记的盲测文件。")
    return FileResponse(ROOT / filename, media_type=media[filename], filename=filename,
                        content_disposition_type="inline" if filename.endswith(".png") else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/api/knowledge/cases/iron-oxide/blind/{target}/open", status_code=201)
def open_blind_case(target: str, reference_set: ReferenceSet = "BSRF_1W1B"):
    from .pro.projects import ProjectStore

    project = create_project(ProjectStore(), target, reference_set)
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
