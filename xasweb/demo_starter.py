"""Create a fresh automatic-analysis project from verified example inputs."""
from contextlib import ExitStack
from io import BytesIO
import json
import os
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, HTTPException

from . import demo_api, demo_exercises
from .pro.auto_contracts import normalize_intent
from .pro.contracts import Project
from .pro.projects import ProjectStore, asset_refs, atomic_write, safe_path

router = APIRouter(tags=["demo-starters"])
MODES = {
    "znse": "exafs", "difference": "series", "preedge": "xanes", "lcf": "xanes",
    "wavelet": "plot", "joint": "exafs", "series": "series", "decomposition": "xanes",
    "repeat-merge": "process",
}


@router.get("/api/demo-starters")
def index():
    installed = demo_api.catalog()
    cases = [{"id": key, "title": demo_api.reviewed()[key]["title"], "task": MODES[key]}
             for key in demo_api.ORDER if key in installed]
    root = demo_api.library_root()
    if root and (root / "advanced/repeat-merge/record.json").is_file():
        record = demo_exercises.record("repeat-merge")
        if record.get("starter"):
            cases.append({"id": record["id"], "title": record["title"], "task": "process"})
    return {"cases": cases}


def selected(rows, identities):
    wanted = set(identities)
    matches = [row for row in rows if row["id"] in wanted]
    if {row["id"] for row in matches} != wanted or len(matches) != len(wanted):
        raise ValueError("A reviewed input is missing or duplicated.")
    return matches


def starter_inputs(source, workflow, delivery, record, intent):
    dataset_ids = intent.dataset_ids + intent.reference_ids
    models = selected(source["models"], [intent.model_id] if intent.model_id else [])
    bindings = [binding for model in models for binding in model["bindings"]]
    processing_ids = {binding["processing_revision_id"] for binding in bindings}
    if intent.use_existing_processing:
        processing_ids.update(workflow["processing_ids"])
    processing = selected(source["processing"], processing_ids)
    paths = selected(source["paths"], {path["path_id"] for binding in bindings for path in binding["paths"]})
    info = {"intent": intent.model_dump(mode="json"), "style": delivery["style"],
            "figure_families": delivery["figure_families"], "presentation": delivery["presentation"],
            "difference_pair": delivery.get("difference_pair")}
    by_processing = {p["id"]: p["dataset_id"] for p in processing}
    info["difference_datasets"] = [by_processing[pid] for pid in info["difference_pair"] or []]
    metadata = {"demo_starter": {"id": record["id"], "recipe": info}}
    if "exercise_source" in source["metadata"]:
        metadata["exercise_source"] = source["metadata"]["exercise_source"]
    if intent.model_recipe_id:
        metadata["automation_model_recipes"] = selected(source["metadata"]["automation_model_recipes"],
                                                        [intent.model_recipe_id])
    calibration_ids = set(intent.calibration_ids.values()) | {p["calibration_id"] for p in processing if p["calibration_id"]}
    return Project(title=record["title"], datasets=selected(source["datasets"], dataset_ids),
                   processing=processing, models=models, paths=paths,
                   structures=selected(source["structures"], {p["structure_id"] for p in paths if p["structure_id"]}),
                   calibrations=selected(source["calibrations"], calibration_ids), metadata=metadata)


def open_verified(stack, record, kind):
    return stack.enter_context(ZipFile(BytesIO(demo_api.checked_asset(record, kind))))


@router.post("/api/demos/{demo_id}/load", status_code=201)
def load_demo(demo_id: str):
    repeat = demo_id == "repeat-merge"
    record = (demo_exercises.record(demo_id) if repeat else
              {**demo_api.get_record(demo_id), "title": demo_api.reviewed()[demo_id]["title"]})
    store = ProjectStore()
    try:
        with ExitStack() as stack:
            archive = open_verified(stack, record, "archive")
            source = json.loads(archive.read("project.json"))
            workflow, = selected(source["metadata"]["automation_runs"], [record["workflow_id"]])
            delivery, = selected(source["metadata"]["automation_deliveries"], [record["delivery_id"]])
            if delivery["workflow_id"] != workflow["id"] or workflow["state"] != "succeeded":
                raise ValueError("The reviewed delivery belongs to a different or incomplete workflow.")
            intent = workflow["intent"]
            if repeat:
                # The delivered figure uses the merged spectrum. Rebuild from the two measured
                # scans and the reviewed author grouping supplied in the pre-merge archive.
                archive = open_verified(stack, record, "starter")
                source = json.loads(archive.read("project.json"))
                if source["metadata"]["exercise_source"]["source_group"] != "FE_SAMPLES.Fe_tubule_zoom7":
                    raise ValueError("The reviewed repeat acquisition group has changed.")
                intent = {"task": "process", "dataset_ids": ["scan0", "scan1"], "requested_operations": [],
                          "series": {"merge_repeats": True},
                          "conditions": {"independent_repeats_confirmed": True, "independent_repeats_note":
                              "Authors explicitly group both same-spot scans in the released Fe_tubule_zoom7 definition."}}
            project = starter_inputs(source, workflow, delivery, record, normalize_intent(intent))
            # Publish a single clean revision only after every referenced input has passed
            # ProjectStore.save's size, SHA-256 and reference checks.
            with TemporaryDirectory(prefix=".demo-load-", dir=store.root) as staging:
                staged = ProjectStore(staging)
                folder = staged.folder(project.id)
                refs = {ref["path"] for ref in asset_refs(project.model_dump(mode="json"))}
                for name in refs:
                    path = safe_path(name)
                    if path.parts[0] != "assets":
                        raise ValueError("A starter attachment is outside the assets directory.")
                    atomic_write(folder.joinpath(*path.parts), archive.read(name))
                project = staged.save(project)
                os.rename(folder, store.folder(project.id))
    except (KeyError, ValueError, TypeError, BadZipFile) as exc:
        raise HTTPException(503, "示例的输入或分析设置未通过完整性校验。") from exc
    return {"project": project, "recipe": project.metadata["demo_starter"]["recipe"]}
