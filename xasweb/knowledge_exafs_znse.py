"""One measured ZnSe first-shell fit, rebuilt from the released raw inputs."""
from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "exafs-znse"
CASE_ID = "exafs-znse"
PAGE = "/knowledge/cases/exafs-znse"
INDEX_ID = "case-exafs-znse"
TITLE = "ZnSe · 第一壳层结构拟合"
ARTICLE_IDS = {INDEX_ID, "guide-G05", "guide-G14", "library-D38"}


@lru_cache(maxsize=1)
def manifest():
    return json.loads((ROOT / "manifest.json").read_bytes())


def public_file(filename):
    record = manifest()["public"].get(filename)
    if record is None:
        raise HTTPException(404, "未找到已登记的专题资源。")
    path = ROOT / filename
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise HTTPException(503, "专题资源的完整性校验未通过。")
    return path, record


@lru_cache(maxsize=1)
def read_case_data():
    path, _ = public_file("case.json")
    return json.loads(path.read_bytes())


def topic_link():
    return {"id": INDEX_ID, "title": TITLE, "url": PAGE}


def index_entry():
    sources = [
        {"id": row["id"], "title": row["title"], "url": row["url"], "locator": row["locator"],
         "access": row["license"], "checked_at": "2026-11-26", "read_scope": "原始谱、路径模型与外部结构比较。"}
        for row in read_case_data()["source_records"]
    ]
    return {
        **topic_link(), "kind": "case", "kind_label": "实测案例", "subtype": "EXAFS 结构拟合",
        "topics": ["exafs", "processing"], "authors": "WebXAS · 据 Larch 实测谱和 Sier 等", "year": 2026,
        "read_status_label": "可复算",
        "aliases": ["ZnSe", "zinc selenide", "硒化锌", "第一壳层", "Zn–Se", "FEFFIT", "Zn K-edge", "结构拟合"],
        "summary": "从锌 K 边透射计数重建吸收谱，验证预处理、Zn–Se 路径、拟合曲线和残差，并核对公开结构对照。",
        "sources": sources,
        "sections": [{
            "id": "znse-first-shell", "title": "从计数通道到第一壳层距离",
            "paragraphs": ["以参考入射与透射计数建立吸收谱，进行背景扣除和傅里叶变换，再拟合已明确指定的 Zn–Se 单散射路径。"],
            "bullets": ["检查透射通道与数据出处", "区分预处理 E₀、k 原点与拟合 ΔE₀", "区分第一壳层距离与未校相 R 空间峰位"],
            "citations": [{"title": row["title"], "url": row["url"], "source_id": row["id"], "locator": row["locator"]}
                          for row in sources],
        }],
    }


def link_context():
    return {"case_id": CASE_ID, "branch": "first-shell", "revision": manifest()["revision"],
            "url": PAGE + "#results", "rule_url": PAGE + "#spectra", "article_url": PAGE + "#read"}


def recipe_and_inputs():
    from .demo_raw import RECIPE_SHA256, _raw_bundle, get_record

    path = ROOT / "raw-recipe.json"
    if path.is_file():
        recipe, _ = public_file(path.name)
        value = json.loads(recipe.read_bytes())
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(canonical).hexdigest() != RECIPE_SHA256:
            raise HTTPException(503, "ZnSe 预处理与模型配方不匹配。")
        inputs = {}
        for key, source in value["inputs"].items():
            f, _ = public_file(source["url"].rsplit("/", 1)[1])
            raw = f.read_bytes()
            if hashlib.sha256(raw).hexdigest() != source["sha256"]:
                raise HTTPException(503, "ZnSe 实测输入不匹配。")
            inputs[key] = raw
        return value, inputs
    return _raw_bundle(get_record("znse")["archive_sha256"])


def workflow_intent(dataset, model):
    return {"task": "exafs", "dataset_ids": [dataset.id], "model_id": model.id,
            "requested_operations": ["structural_fit"], "use_existing_processing": True,
            "fit": {"max_starts": 1}}


def context_for_workflow(project, intent, processing, runs):
    from .models import Mapping, Parameters

    origin = project.metadata.get("knowledge_context")
    link = link_context()
    if origin.get("revision") != link["revision"] or origin.get("branch") != link["branch"]:
        return None
    recipe, _ = recipe_and_inputs()
    expected_model = recipe["model"]
    expected_input = recipe["inputs"]["spectrum"]["sha256"]
    expected_path = recipe["inputs"]["path"]["sha256"]
    result = runs[0].result if len(runs) == 1 else None
    dataset = next((d for d in project.datasets if d.id == "znse"), None)
    pp = processing.get("znse")
    matched = False
    if dataset and pp and result and result.converged:
        snapshot = runs[0].input_snapshot
        model = snapshot.model
        binding, = expected_model["bindings"]
        fits = {p.id: p.value for p in result.parameters}
        matched = (
            intent.task == "exafs" and intent.dataset_ids == ["znse"]
            and intent.requested_operations == ["structural_fit"] and intent.model_id == expected_model["id"]
            and intent.fit == {"max_starts": 1} and not intent.processing_overrides and not intent.calibration_ids
            and intent.use_existing_processing
            and dataset.raw_file.sha256 == expected_input and dataset.mapping == Mapping.model_validate(recipe["mapping"])
            and pp.parameters == Parameters.model_validate(recipe["processing"]) and pp.calibration_id is None
            and len(model.bindings) == len(snapshot.paths) == 1 and snapshot.paths[0].source_file.sha256 == expected_path
            and model.bindings[0].transform.model_dump(mode="json") == binding["transform"]
            and len(model.bindings[0].paths) == 1
            and model.bindings[0].paths[0].expressions == binding["paths"][0]["expressions"]
            and model.parameters.model_dump(mode="json") == expected_model["parameters"]
            and abs(snapshot.paths[0].reff + fits["del_r"] - recipe["expected_distance_A"]) <= recipe["replay_tolerance_A"]
        )
    return {**link, "matches_recipe": matched}


@router.get("/api/knowledge/cases/exafs-znse")
def read_case():
    return read_case_data()


@router.get("/api/knowledge/cases/exafs-znse/assets/{filename}")
def case_asset(filename: str):
    path, record = public_file(filename)
    return FileResponse(path, media_type=record["media_type"], headers={
        "X-Content-SHA256": record["sha256"], "X-Content-Type-Options": "nosniff",
    })


@router.post("/api/knowledge/cases/exafs-znse/setup/open", status_code=201)
def open_setup():
    from .models import Mapping, Parameters
    from .pro.api import validate_model_in_project
    from .pro.contracts import Dataset, ModelRevision, Project
    from .pro.paths import parse_path
    from .pro.preprocessing import process_dataset
    from .pro.projects import ProjectStore

    recipe, files = recipe_and_inputs()
    store = ProjectStore()
    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        local = ProjectStore(staging)
        project = Project(title=TITLE)
        filename = recipe["inputs"]["spectrum"]["url"].rsplit("/", 1)[1]
        dataset = Dataset(
            id="znse", filename=filename, kind="mu", element="Zn", edge="K",
            raw_file=local.put_asset(project.id, files["spectrum"], filename),
            mapping=Mapping.model_validate(recipe["mapping"]),
            metadata={"mapping_confirmed": True, "display_name": "ZnSe", "data_kind": "experimental",
                      "mapping_evidence": recipe["mapping_basis"], "source_url": recipe["inputs"]["spectrum"]["url"]},
        )
        project.datasets.append(dataset)
        project = local.save(project)
        pp = process_dataset(local, project.id, dataset.id, Parameters.model_validate(recipe["processing"]))
        filename = recipe["inputs"]["path"]["url"].rsplit("/", 1)[1]
        path = parse_path(local, project.id, files["path"], filename, element="Zn", edge="K", absorber_site="zn_site")
        binding, = recipe["model"]["bindings"]
        path_binding, = binding["paths"]
        bound = {**binding, "dataset_id": dataset.id, "processing_revision_id": pp.id, "noise": pp.noise,
                 "paths": [{**path_binding, "path_id": path.id}]}
        model = ModelRevision.model_validate({**recipe["model"], "bindings": [bound]})
        project.processing.append(pp)
        project.paths.append(path)
        validate_model_in_project(project, model)
        project.models.append(model)
        project.metadata = {"knowledge_context": link_context(), "demo_starter": {
            "id": "znse", "recipe": {"intent": workflow_intent(dataset, model), "style": {},
                                     "figure_families": ["F04", "F05", "F07", "F11"], "presentation": "individual",
                                     "difference_pair": None, "difference_datasets": []},
        }}
        project = local.save(project, expected_revision=project.revision)
        os.rename(local.folder(project.id), store.folder(project.id))
    return {"url": f"/auto?project={project.id}", "project_id": project.id}
