"""Replay the frozen same-batch analyses of one natural iron ore."""
import json
from functools import lru_cache
from hashlib import sha256
from math import isclose
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .models import Mapping, Parameters

router = APIRouter()
ROOT = Path(__file__).parent / "knowledge" / "cases" / "iron-ore-holdout"
PAGE = "/knowledge/cases/iron-oxide"
API = "/api/knowledge/cases/iron-oxide/ore-holdout"
CASE_ID = "iron-ore-holdout"
MAPPING = Mapping(mode="transmission", signal=1, reference=2)
NOTE = "同一实验室测量批次的 Fe K 边透射计数，沿用归档能轴。结果用于相族筛查。"


@lru_cache(maxsize=1)
def record():
    return json.loads((ROOT / "case.json").read_bytes())


def checked_bytes(name, digest):
    payload = (ROOT / name).read_bytes()
    if sha256(payload).hexdigest() != digest:
        raise HTTPException(503, "天然铁矿案例文件未通过完整性校验。")
    return payload


def context(session):
    base = f"{PAGE}?ore-session={session}"
    return {"case_id": CASE_ID, "revision": record()["revision"], "branch": "same-batch",
            "dataset": session, "url": base + "#ore-holdout", "rule_url": base + "#ore-holdout-method",
            "article_url": base + "#ore-holdout-sources"}


def fit_intent(spec):
    return {
        "task": "xanes", "dataset_ids": ["B01"], "reference_ids": spec["reference_ids"],
        "requested_operations": ["lcf"], "use_existing_processing": True,
        "conditions": {"reference_applicability_confirmed": True, "reference_applicability_note": NOTE},
        "lcf": record()["fit"],
    }


def normalization(file):
    return Parameters(**(record()["normalization"] | {"e0": file["e0"]}))


def context_for_workflow(project, intent, processing, results):
    origin = project.metadata["knowledge_context"]
    session = origin.get("dataset")
    source = record()
    if (not isinstance(session, str) or session not in source["sessions"]
            or origin.get("revision") != source["revision"] or origin.get("branch") != "same-batch"):
        return None
    spec = source["sessions"][session]
    target = results[0] if len(results) == 1 else {}
    diagnostics = target.get("diagnostics", {})
    by_id = {d.id: d for d in project.datasets}
    matched = (
        intent.task == "xanes" and intent.requested_operations == ["lcf"]
        and intent.dataset_ids == ["B01"] and intent.reference_ids == spec["reference_ids"]
        and intent.lcf == source["fit"] and intent.use_existing_processing
        and not intent.processing_overrides and not intent.calibration_ids and not intent.series
        and target.get("interpretation_scope", {}).get("quantity") == spec["interpretation_scope"]
        and diagnostics.get("reference_span", {}).get("status") == spec["reference_span"]
        and isclose(diagnostics.get("rms", float("inf")), spec["rms"], rel_tol=0, abs_tol=1e-12)
        and all(key in by_id and key in processing and by_id[key].mapping == MAPPING
                and (by_id[key].kind, by_id[key].element, by_id[key].edge) == ("mu", "Fe", "K")
                and by_id[key].raw_file.sha256 == processing[key].metadata.get("source_sha256") == file["sha256"]
                and processing[key].parameters == normalization(file) and processing[key].calibration_id is None
                and processing[key].metadata.get("normalization_only") is True
                for key, file in spec["files"].items())
    )
    return {**context(session), "matches_recipe": matched}


def create_project(store, session, spec):
    from .pro.contracts import Dataset, Project
    from .pro.preprocessing import commit_processing, process_dataset
    from .pro.projects import ProjectStore

    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title=f"天然铁矿 · {spec['year']} 同批参考")
        source = record()
        origin = context(session)
        project.metadata = {"knowledge_context": origin, "demo_starter": {
            "id": CASE_ID, "recipe": {"intent": fit_intent(spec), "style": {}, "figure_families": ["F09"],
                                     "presentation": "individual", "difference_pair": None, "difference_datasets": []},
        }}
        for key, file in spec["files"].items():
            name = Path(file["file"]).name
            asset = local.put_asset(project.id, checked_bytes(file["file"], file["sha256"]), name)
            project.datasets.append(Dataset(
                id=key, filename=name, kind="mu", element="Fe", edge="K", raw_file=asset, mapping=MAPPING,
                metadata={"mapping_confirmed": True, "data_kind": "experimental", "display_name": file["name"],
                          "knowledge_source": {"doi": source["source"]["dataset_doi"],
                                               "license": source["source"]["license"],
                                               "study_revision": origin["revision"],
                                               "locator": f"{session} / {key}, frozen replay input",
                                               "signal": "Fe K-edge transmission counts: energy_eV, It, I0"}},
            ))
        project = local.save(project)
        for key, file in spec["files"].items():
            processed = process_dataset(local, project.id, key, normalization(file), normalization_only=True)
            project = commit_processing(local, project.id, processed, project.revision)
        os.rename(local.folder(project.id), store.folder(project.id))
    return project


@router.get(API)
def read_case():
    return record()


@router.get(API + "/download/{filename}")
def download(filename: str):
    asset = record()["assets"].get(filename)
    if asset is None:
        raise HTTPException(404, "未找到已登记的天然铁矿案例文件。")
    disposition = "inline" if filename.endswith(".png") else "attachment"
    return Response(checked_bytes(filename, asset["sha256"]), media_type=asset["media_type"], headers={
        "Content-Disposition": f'{disposition}; filename="{filename}"',
        "X-Content-SHA256": asset["sha256"], "X-Content-Type-Options": "nosniff",
    })


@router.post(API + "/{session}/open", status_code=201)
def open_case(session: str):
    from .pro.projects import ProjectStore

    spec = record()["sessions"].get(session)
    if spec is None:
        raise HTTPException(404, "未找到该测量轮次。")
    project = create_project(ProjectStore(), session, spec)
    return {"project_id": project.id, "workbench_url": f"/auto?project={project.id}"}
