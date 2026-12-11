"""Reopen a frozen Fe K-edge tailings reference comparison."""
import json
import os
from functools import lru_cache
from hashlib import sha256
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .models import Mapping, Parameters

router = APIRouter()
CASE_ID = "iron-tailings"
PAGE = "/knowledge/cases/iron-oxide"
API = "/api/knowledge/cases/iron-oxide/tailings"
ROOT = Path(__file__).parent / "knowledge" / "cases" / CASE_ID
BRANCH = "same-study-reference"
MAPPING = Mapping(mode="mu", signal=1)
NOTE = "沿用作者的铁箔能标与同研究参比。仅核查物相家族的可判定性。"


@lru_cache(maxsize=1)
def record():
    return json.loads((ROOT / "case.json").read_bytes())


def checked_bytes(name, digest):
    try:
        body = (ROOT / name).read_bytes()
    except FileNotFoundError as error:
        raise HTTPException(503, "铁矿尾矿案例文件缺失。") from error
    if sha256(body).hexdigest() != digest:
        raise HTTPException(503, "铁矿尾矿案例文件未通过完整性校验。")
    return body


def context(sample):
    page = f"{PAGE}?tailings-sample={sample}#{CASE_ID}"
    return {
        "case_id": CASE_ID, "revision": record()["revision"], "branch": BRANCH,
        "dataset": sample, "url": page, "rule_url": page + "-method", "article_url": page + "-sources",
    }


def intent_for(sample):
    source = record()
    return {
        "task": "xanes", "dataset_ids": [sample], "reference_ids": source["reference_ids"],
        "requested_operations": ["lcf"], "use_existing_processing": True,
        "conditions": {"reference_applicability_confirmed": True, "reference_applicability_note": NOTE},
        "lcf": source["fit"],
    }


def normalization(file):
    return Parameters(**(record()["normalization"] | {"e0": file["e0"]}))


def context_for_workflow(project, intent, processing, results):
    source = record()
    origin = project.metadata["knowledge_context"]
    sample = origin.get("dataset")
    if not isinstance(sample, str) or origin.get("revision") != source["revision"] or origin.get("branch") != BRANCH:
        return None
    specimen = next((row for row in source["specimens"] if row["id"] == sample), None)
    if specimen is None:
        return None

    result = results[0] if len(results) == 1 else {}
    diagnostic = result.get("diagnostics", {})
    span = diagnostic.get("reference_span", {})
    rms = diagnostic.get("rms")
    actual = result.get("coefficients") or []
    coefficients = specimen["coefficients"]
    datasets = {d.id: d for d in project.datasets}
    files = {key: source["inputs"][key] for key in [sample, *source["reference_ids"]]}
    matched = (
        intent.task == "xanes" and intent.requested_operations == ["lcf"]
        and intent.dataset_ids == [sample] and intent.reference_ids == source["reference_ids"]
        and intent.conditions == intent_for(sample)["conditions"]
        and intent.lcf == source["fit"] and intent.use_existing_processing
        and not intent.processing_overrides and not intent.calibration_ids and not intent.series
        and result.get("interpretation_scope", {}).get("quantity") == specimen["interpretation_scope"]
        and result.get("interpretation_scope", {}).get("mass_fraction") == "not_estimated"
        and len(actual) == len(coefficients)
        and all(isclose(a, b, rel_tol=0, abs_tol=1e-10) for a, b in zip(actual, coefficients))
        and span.get("status") == specimen["reference_span"]
        and rms is not None and isclose(rms, specimen["rms"], rel_tol=0, abs_tol=1e-12)
        and all(key in datasets and key in processing and datasets[key].mapping == MAPPING
                and (datasets[key].kind, datasets[key].element, datasets[key].edge) == ("mu", "Fe", "K")
                and datasets[key].raw_file.sha256 == processing[key].metadata.get("source_sha256") == file["sha256"]
                and processing[key].parameters == normalization(file) and processing[key].calibration_id is None
                and processing[key].metadata.get("normalization_only") is True for key, file in files.items())
    )
    return {**context(sample), "matches_recipe": matched, "reference_span": span.get("status")}


def create_project(store, sample):
    from .pro.contracts import Dataset, Project
    from .pro.preprocessing import commit_processing, process_dataset
    from .pro.projects import ProjectStore

    source = record()
    files = {key: source["inputs"][key] for key in [sample, *source["reference_ids"]]}
    origin = context(sample)
    with TemporaryDirectory(prefix=".iron-tailings-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title="铁矿尾矿 · " + files[sample]["name"])
        project.metadata = {
            "knowledge_context": origin,
            "demo_starter": {
                "id": CASE_ID,
                "recipe": {"intent": intent_for(sample), "style": {}, "figure_families": ["F09"],
                           "presentation": "individual", "difference_pair": None, "difference_datasets": []},
            },
        }
        for key, file in files.items():
            name = Path(file["file"]).name
            asset = local.put_asset(project.id, checked_bytes(file["file"], file["sha256"]), name)
            project.datasets.append(Dataset(
                id=key, filename=name, kind="mu", element="Fe", edge="K", raw_file=asset, mapping=MAPPING,
                metadata={
                    "mapping_confirmed": True, "data_kind": "experimental", "display_name": file["name"],
                    "knowledge_source": {"doi": source["source"]["dataset_doi"], "license": source["source"]["license"],
                                         "study_revision": origin["revision"], "locator": file["archived_group"],
                                         "source_project_sha256": file["source_project_sha256"],
                                         "author_offset_eV": file["author_offset_eV"],
                                         "signal": "Archived transmission mu(E) on author-shifted energy axis"},
                },
            ))
        project = local.save(project)
        for key, file in files.items():
            result = process_dataset(local, project.id, key, normalization(file), normalization_only=True)
            project = commit_processing(local, project.id, result, project.revision)
        os.rename(local.folder(project.id), store.folder(project.id))
    return project


@router.get(API)
def read_case():
    source = record()
    fields = ("revision", "source", "summary", "arms", "specimens", "example_id", "assets")
    return {key: source[key] for key in fields}


@router.get(API + "/download/{filename}")
def download(filename: str):
    asset = record()["assets"].get(filename)
    if asset is None:
        raise HTTPException(404, "未找到已登记的铁矿尾矿案例文件。")
    disposition = "inline" if filename.endswith(".png") else "attachment"
    return Response(
        checked_bytes(filename, asset["sha256"]), media_type=asset["media_type"],
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"',
                 "X-Content-SHA256": asset["sha256"], "X-Content-Type-Options": "nosniff"},
    )


@router.post(API + "/{sample}/open", status_code=201)
def open_case(sample: str):
    from .pro.projects import ProjectStore

    if not any(row["id"] == sample for row in record()["specimens"]):
        raise HTTPException(404, "未找到该铁矿尾矿试样。")
    project = create_project(ProjectStore(), sample)
    return {"project_id": project.id, "workbench_url": f"/auto?project={project.id}"}
