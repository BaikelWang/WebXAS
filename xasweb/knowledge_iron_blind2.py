"""Second independent iron study with a frozen, foil-calibrated recipe."""
from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "iron-blind2"
PAGE = "/knowledge/cases/iron-oxide"
CASE_ID = "iron-blind2"
REVISION = "20261126.1"
GROUPS = ("matched", "mixed")
Branch = Literal["matched", "mixed"]
EDGE_EV = 7112.0
FOIL_HALF_WINDOW = 8.0
FOIL_MAX_SHIFT = 2.0
SETTINGS = dict(e0=EDGE_EV, pre1=-11.0, pre2=-4.5, norm1=39.0, norm2=47.0, nnorm=1)
FIT = {"window_eV": [7110.0, 7150.0], "objective": "absorption",
       "normalization_ordinate": "norm", "sum_to_one": True}
NOTES = {
    "matched": "荧光样品对照同批荧光端元。固定 Fe 箔能标及归一化，比较谱形拟合；样品与端元代表性仍需独立证据。",
    "mixed": "在同批荧光端元基础上引入透射端元，作为参考转移敏感性对照。两组均使用相同 Fe 箔校准条件。"
}


@lru_cache(maxsize=1)
def inputs():
    return json.loads((ROOT / "inputs.json").read_bytes())


def input_bytes(record):
    payload = (ROOT / record["file"]).read_bytes()
    if hashlib.sha256(payload).hexdigest() != record["sha256"]:
        raise HTTPException(503, "第二批盲测输入未通过完整性校验。")
    return payload


def context(target, branch):
    base = PAGE + "?batch2-sample=" + target + "&batch2-reference=" + branch
    return {"case_id": CASE_ID, "revision": REVISION, "branch": branch, "dataset": target,
            "url": base + "#blind-batch2", "rule_url": base + "#blind-batch2-method",
            "article_url": base + "#blind-batch2-sources"}


def fit_intent(target, branch):
    return {"task": "xanes", "dataset_ids": [target], "reference_ids": inputs()["groups"][branch],
            "requested_operations": ["lcf"], "use_existing_processing": True,
            "conditions": {"reference_applicability_confirmed": True, "reference_applicability_note": NOTES[branch]},
            "lcf": dict(FIT)}


def context_for_workflow(project, intent, processing, results):
    from .models import Mapping, Parameters

    origin = project.metadata.get("knowledge_context")
    if origin.get("case_id") != CASE_ID or origin.get("revision") != REVISION:
        return None
    target, branch = origin.get("dataset"), origin.get("branch")
    source = inputs()
    if not isinstance(target, str) or target not in source["targets"] or branch not in GROUPS:
        return None
    refs = source["groups"][branch]
    records = {target: source["targets"][target], **{key: source["references"][key] for key in refs}}
    by_id = {d.id: d for d in project.datasets}
    cals = {cal.id: cal for cal in project.calibrations}
    exact = (
        intent.task == "xanes" and intent.requested_operations == ["lcf"] and intent.dataset_ids == [target]
        and intent.reference_ids == refs and intent.lcf == FIT and intent.use_existing_processing
        and not intent.processing_overrides and not intent.calibration_ids and not intent.series
        and len(results) == 1
    )
    if exact:
        for key, record in records.items():
            d = by_id.get(key)
            p = processing.get(key)
            cal = cals.get(p.calibration_id) if p else None
            foil_ids = list(source["foils"])
            foils = [by_id.get(fid) for fid in foil_ids]
            if not (d and p and cal and all(foils) and d.raw_file.sha256 == record["sha256"]
                    and d.mapping == Mapping(mode="mu") and (d.element, d.edge) == ("Fe", "K")
                    and p.parameters == Parameters(**SETTINGS)
                    and cal.reference_dataset_ids == foil_ids and cal.conditions.get("mode") == "two-foil mean"
                    and all(f.raw_file.sha256 == source["foils"][f.id]["sha256"] for f in foils)):
                exact = False
                break
    return {**context(target, branch), "matches_recipe": exact}


def create_project(store, target, branch, *, repeat=None):
    from .models import Mapping, Parameters
    from .pro.auto_processing import estimate_reference_calibration
    from .pro.contracts import Calibration, Dataset, Project
    from .pro.preprocessing import process_dataset
    from .pro.projects import ProjectStore

    source = inputs()
    if target not in source["targets"]:
        raise HTTPException(404, "找不到该盲样。")
    spectra = {target: source["targets"][target], **{key: source["references"][key] for key in source["groups"][branch]}}
    if repeat is not None:
        spectra[target] = {**spectra[target], **spectra[target]["repeat_files"][repeat],
                           "stage": "recorded independent repeat scan"}

    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title=f"铁氧化物 · 第二批盲测 · {target}")
        for key, rec in {**spectra, **source["foils"]}.items():
            payload = input_bytes(rec)
            name = rec["file"]
            asset = local.put_asset(project.id, payload, name)
            project.datasets.append(Dataset(
                id=key, filename=name, raw_file=asset, kind="mu", element="Fe", edge="K",
                mapping=Mapping(mode="mu"), metadata={
                    "mapping_confirmed": True, "data_kind": "experimental",
                    "display_name": rec.get("name", key),
                    "knowledge_source": {"doi": source["data_doi"], "license": source["license"],
                                         "signal": rec["signal"], "stage": rec.get("stage", "declared original signal"),
                                         "study_revision": REVISION},
                },
            ))
        project = local.save(project)
        calibrations = {}
        for key in source["foils"]:
            foil = estimate_reference_calibration(local, project.id, key, EDGE_EV, standard_confirmed=True,
                       search_half_width_eV=FOIL_HALF_WINDOW, max_shift_eV=FOIL_MAX_SHIFT,
                       note="源数据归档的 Fe 箔透射 log(I0/I1)，采用近边一阶导数最大值；两次箔测量独立保留。",
                       applicability_conditions={"scope": "author Fe K beamtime archive", "reference": key})
            calibrations[key] = foil
        shifts = [cal.value for cal in calibrations.values()]
        if max(shifts) - min(shifts) > 0.5 + 1e-9:
            raise HTTPException(422, "两次铁箔的能标差超过预登记的 0.5 eV。")
        common = Calibration(
            id="foil_mean_calibration", kind="energy", unit="eV", value=sum(shifts)/len(shifts), element="Fe", edge="K",
            reference_dataset_ids=list(calibrations), applicability_note="采用本批两次铁箔实测的平均校准量。未建立逐点箔对应，网格分辨下限为 0.5 eV。",
            conditions={"mode": "two-foil mean", "foil_shifts_eV": shifts, "target_eV": EDGE_EV,
                        "absolute_grid_floor_eV": 0.5, "spot_matching": "unavailable"},
        )
        project.calibrations = [*calibrations.values(), common]
        project = local.save(project, expected_revision=project.revision)
        project.processing = [
            process_dataset(local, project.id, key, Parameters(**SETTINGS),
                            calibration_id=common.id, normalization_only=True)
            for key, rec in spectra.items()
        ]
        project.metadata = {"knowledge_context": context(target, branch), "demo_starter": {
            "id": "iron-blind2", "recipe": {"intent": fit_intent(target, branch), "style": {},
                 "figure_families": ["F09"], "presentation": "individual", "difference_pair": None, "difference_datasets": []},
        }}
        project = local.save(project, expected_revision=project.revision)
        os.rename(local.folder(project.id), store.folder(project.id))
    return project


@router.get("/api/knowledge/cases/iron-oxide/blind-batch2")
def read_case():
    return json.loads((ROOT / "comparison.json").read_bytes())


@router.get("/api/knowledge/cases/iron-oxide/blind-batch2/download/{filename}")
def download(filename: str):
    media = {"blind-batch2.csv": "text/csv", "blind-batch2-evidence.zip": "application/zip",
             "blind-batch2-plot.png": "image/png"}
    if filename not in media:
        raise HTTPException(404, "未找到已登记的第二批盲测文件。")
    return FileResponse(ROOT / filename, media_type=media[filename], filename=filename,
                        content_disposition_type="inline" if filename.endswith(".png") else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/api/knowledge/cases/iron-oxide/blind-batch2/{target}/open", status_code=201)
def open_case(target: str, branch: Branch = "matched"):
    from .pro.projects import ProjectStore

    project = create_project(ProjectStore(), target, branch)
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
