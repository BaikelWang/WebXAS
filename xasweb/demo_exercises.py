"""Expert practice projects with a documented experimental or numerical control."""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .demo_api import checked_asset, library_root
from .pro.projects import ProjectStore

router = APIRouter(prefix="/api/demo-exercises", tags=["demos"])
EXERCISES = ("repeat-merge", "energy-calibration", "cif-feff", "external-plot")


def record(exercise_id):
    root = library_root()
    if root and exercise_id in EXERCISES:
        path = root / "advanced" / exercise_id / "record.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["id"] == exercise_id:
                data["archive_sha256"] = data["sha256"]
                return data
    raise HTTPException(404, "未安装此专项练习。")


def public(row):
    fields = ("id", "title", "sample", "metric", "scope", "steps", "source_url",
              "source_label", "sources", "license", "workspace", "figure_count")
    return {**{key: row[key] for key in fields if key in row}, "has_starter": bool(row.get("starter"))}


@router.get("")
def index():
    root = library_root()
    return {"exercises": [public(record(key)) for key in EXERCISES
                          if root and (root / "advanced" / key / "record.json").is_file()]}


@router.get("/{exercise_id}/preview")
def preview(exercise_id: str):
    return Response(checked_asset(record(exercise_id), "preview"), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300"})


@router.get("/{exercise_id}/archive")
def archive(exercise_id: str):
    row = record(exercise_id)
    return Response(checked_asset(row, "archive"), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{exercise_id}.webxas.zip"'})


@router.post("/{exercise_id}/open", status_code=201)
def open_exercise(exercise_id: str, starter: bool = False):
    row = record(exercise_id)
    if starter and not row.get("starter"):
        raise HTTPException(404, "此练习没有单独的起始工程。")
    kind = "starter" if starter else "archive"
    store = ProjectStore()
    project = store.import_archive(checked_asset(row, kind))
    project.metadata["demo_exercise"] = exercise_id
    project = store.save(project, expected_revision=project.revision)
    workspace = "pro" if row["workspace"] == "pro" else "auto"
    fragment = "#model-section" if exercise_id == "cif-feff" else ""
    return {"project_id": project.id, "url": f"/{workspace}?project={project.id}{fragment}"}
