"""DANOISE measured Fe K-edge sequence and its reproducible workbench recipe."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["knowledge-case"])
ROOT = Path(__file__).resolve().parent / "knowledge" / "cases" / "danoise"
CASE_ID = "danoise"
PAGE = "/knowledge/cases/danoise"
INDEX_ID = "case-danoise-operando"
ARTICLE_IDS = {INDEX_ID, "guide-G17", "library-P16", "case-XR-P006"}
STATE_KEY = "nominal_exposure_midpoint_s"
MATRIX = "lfp-fe-k-binned.csv"
FRAME_IDS = tuple(f"frame_{number:02}" for number in range(1, 66))
DATA_DOI = "10.5281/zenodo.14922524"
SOURCE_MEMBER = "01_XANES/LFP/LFP_3xBin_01-65.dat"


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
    return {"id": INDEX_ID, "title": "电池充放电中的 Fe K 边", "url": PAGE}


def index_entry():
    sources = [
        {**row, "access": row["license"], "checked_at": "2026-11-26",
         "read_scope": "论文方法、时间映射与实验数据。"}
        for row in read_case_data()["source_records"]
    ]
    return {
        **topic_link(), "kind": "case", "kind_label": "实测案例", "subtype": "原位时间序列",
        "topics": ["operando", "measurement"], "authors": "DANOISE 论文与开放数据",
        "year": 2025, "read_status_label": "可复算",
        "aliases": ["DANOISE", "LiFePO₄", "LiFePO4", "磷酸铁锂", "Fe K-edge",
                    "时间序列", "operando XANES", "充放电时序", "电池原位"],
        "summary": "逐帧核对磷酸铁锂电池 65 条 Fe K 边谱与充电、静置和放电区间，复算吸收边趋势和近边谱热图。",
        "sources": [{key: val for key, val in row.items() if key in
                     {"id", "title", "url", "locator", "access", "checked_at", "read_scope"}} for row in sources],
        "sections": [{
            "id": "operando-state-mapping", "title": "原位谱的时间和工况",
            "paragraphs": ["按作者状态表登记逐帧工况，以名义曝光中点作为时间坐标。"
                           "论文电位曲线的采样时间另行保留。"],
            "bullets": ["核对测量及分箱方式", "检查吸收边趋势和近边谱热图", "查看每帧状态及时间坐标的出处"],
            "citations": [{"title": row["title"], "url": row["url"], "source_id": row["id"],
                           "locator": row["locator"]} for row in sources],
        }],
    }


@lru_cache(maxsize=1)
def inputs():
    frame_path, _ = public_file("frames.json")
    data_path, _ = public_file(MATRIX)
    mapping = json.loads(frame_path.read_bytes())
    frames = {frame["id"]: frame for frame in mapping["frames"]}
    reader = csv.reader(io.StringIO(data_path.read_text(encoding="utf-8")))
    header, *matrix = reader
    expect = ["energy_eV", *FRAME_IDS]
    if header != expect or list(frames) != list(FRAME_IDS) or not matrix:
        raise HTTPException(503, "谱图列与帧清单不一致。")
    columns = list(zip(*matrix, strict=True))
    if len(columns) != len(expect):
        raise HTTPException(503, "谱图列与帧清单不一致。")
    data = {
        did: "".join(f"{energy},{signal}\n" for energy, signal in zip(columns[0], column, strict=True)
                     if signal.casefold() != "nan").encode()
        for did, column in zip(FRAME_IDS, columns[1:], strict=True)
    }
    return mapping, frames, data


def conditions_for(frame):
    return {STATE_KEY: frame["time_mid_s"], "author_state": frame["state"],
            "exposure_start_s": frame["time_start_s"], "exposure_end_s": frame["time_end_s"]}


def link_context():
    return {"case_id": CASE_ID, "revision": manifest()["revision"], "branch": "series",
            "url": PAGE + "#results", "rule_url": PAGE + "#spectra", "article_url": PAGE + "#read"}


def intent_for():
    return {"task": "series", "dataset_ids": list(FRAME_IDS), "requested_operations": [],
            "series": {"state_key": STATE_KEY, "near_edge_only": True}}


def context_for_workflow(project, intent, processing, series):
    from .models import Mapping

    origin = project.metadata.get("knowledge_context")
    if not isinstance(origin, dict) or origin.get("case_id") != CASE_ID or origin.get("branch") != "series":
        return None
    link = link_context()
    if origin.get("revision") != link["revision"]:
        return None
    _, frames, data = inputs()
    datasets = {d.id: d for d in project.datasets}
    matching = (
        intent.task == "series" and intent.requested_operations == []
        and intent.dataset_ids == list(FRAME_IDS) and not intent.reference_ids
        and intent.series == {"state_key": STATE_KEY, "near_edge_only": True} and not intent.conditions
        and not intent.calibration_ids and not intent.processing_overrides and not intent.use_existing_processing
        and isinstance(series, dict) and series.get("matrix_dataset_ids") == list(FRAME_IDS)
        and all(
            did in processing and did in datasets
            and datasets[did].raw_file.sha256 == hashlib.sha256(data[did]).hexdigest()
            and datasets[did].mapping == Mapping(mode="mu")
            and (datasets[did].kind, datasets[did].element, datasets[did].edge) == ("mu", "Fe", "K")
            and datasets[did].conditions == conditions_for(frames[did])
            and processing[did].calibration_id is None
            and processing[did].metadata.get("normalization_only") is True
            for did in FRAME_IDS
        )
    )
    return {**link, "matches_recipe": matching}


@router.get("/api/knowledge/cases/danoise")
def read_case():
    return read_case_data()


@router.get("/api/knowledge/cases/danoise/assets/{filename}")
def case_asset(filename: str):
    path, record = public_file(filename)
    return FileResponse(path, media_type=record["media_type"], headers={
        "X-Content-SHA256": record["sha256"], "X-Content-Type-Options": "nosniff",
    })


@router.post("/api/knowledge/cases/danoise/series/open", status_code=201)
def open_series():
    from .models import Mapping
    from .pro.contracts import Dataset, Project
    from .pro.projects import ProjectStore

    mapping, frames, data = inputs()
    store = ProjectStore()
    with TemporaryDirectory(prefix=".knowledge-case-", dir=store.root) as staging:
        isolated = ProjectStore(staging)
        project = Project(title="DANOISE · 磷酸铁锂充放电")
        for did in FRAME_IDS:
            frame = frames[did]
            filename = f"LFP_Fe_K_{frame['index']:02}.csv"
            asset = isolated.put_asset(project.id, data[did], filename)
            project.datasets.append(Dataset(
                id=did, filename=filename, raw_file=asset, kind="mu", element="Fe", edge="K",
                sample_id="lfp-operando-cell", mapping=Mapping(mode="mu"), conditions=conditions_for(frame),
                metadata={"mapping_confirmed": True, "display_name": f"第 {frame['index']:02} 帧",
                          "knowledge_source": {"doi": DATA_DOI, "license": "CC BY 4.0",
                                               "member": mapping.get("source_member", SOURCE_MEMBER),
                                               "column": frame["source_column"],
                                               "study_revision": manifest()["revision"]}},
            ))
        project.metadata = {"knowledge_context": link_context(), "demo_starter": {
            "id": "danoise", "recipe": {"intent": intent_for(), "style": {},
                                       "figure_families": ["F10"], "presentation": "individual",
                                       "difference_pair": None, "difference_datasets": []},
        }}
        project = isolated.save(project)
        os.rename(isolated.folder(project.id), store.folder(project.id))
    return {"workbench_url": f"/auto?project={project.id}", "project_id": project.id}
