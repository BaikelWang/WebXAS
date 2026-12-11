"""Fixed source inputs and the audited raw-to-fit recipe for the ZnSe tutorial."""
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from typing import Literal
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .demo_api import checked_asset, get_record

router = APIRouter(prefix="/api/demos/znse/raw", tags=["demos"])
SOURCE = "https://raw.githubusercontent.com/xraypy/xraylarch/2026.3.1/examples/"
INPUTS = {
    "spectrum": {
        "url": SOURCE + "xafsdata/znse_zn_xafs.001",
        "sha256": "9a60a114bf1da7da96490c09deb2cd58eadf0b2d02fa14e7e42db6eb2fadf4b8",
    },
    "path": {
        "url": SOURCE + "feffit/Feff_ZnSe/feff_znse.dat",
        "sha256": "3783a12f2d65e0ee741126018e95768398da280b19fe59c195c5009b604a80a5",
    },
}
# Canonical JSON of the released, validated portable raw-counts replay recipe.
RECIPE_SHA256 = "f5f1a36ffb38da4854a1174c0517e85e196dd16e92133b3fb60b49e3093a7120"


@lru_cache(maxsize=2)
def _raw_bundle(archive_hash):
    record = get_record("znse")
    if record["archive_sha256"] != archive_hash:
        raise HTTPException(503, "示例已更新，请重新获取复算配方。")
    archive = checked_asset(record, "archive")
    try:
        with ZipFile(BytesIO(archive)) as z:
            project = json.loads(z.read("project.json"))
            model = next(m for m in project["models"] if m["id"] == "znse_macro_supported_current")
            binding, = model["bindings"]
            path_binding, = binding["paths"]
            dataset = next(d for d in project["datasets"] if d["id"] == binding["dataset_id"])
            process = next(p for p in project["processing"] if p["id"] == binding["processing_revision_id"])
            path = next(p for p in project["paths"] if p["id"] == path_binding["path_id"])
            raw = {
                "spectrum": z.read(dataset["raw_file"]["path"]),
                "path": z.read(path["source_file"]["path"]),
            }
        for key, payload in raw.items():
            if sha256(payload).hexdigest() != INPUTS[key]["sha256"]:
                raise ValueError("raw input identity")
        # Bind only after this viewer's uploads and processing have acquired fresh IDs.
        binding.update(dataset_id="uploaded_dataset", processing_revision_id="uploaded_processing", noise=None)
        path_binding["path_id"] = "uploaded_feff"
        recipe = {
            "inputs": INPUTS,
            "mapping": dataset["mapping"],
            "mapping_basis": "EPICS P1 energy / P2 count time / D1 I0 / D2 I1, official Larch 2026.3.1",
            "processing": process["parameters"],
            "model": model,
            "expected_distance_A": 2.448891736033981,
            "replay_tolerance_A": 0.0001,
        }
        canonical = json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode()
        if sha256(canonical).hexdigest() != RECIPE_SHA256:
            raise ValueError("raw recipe identity")
    except (KeyError, ValueError, StopIteration) as exc:
        raise HTTPException(503, "ZnSe 原始文件或固定配方未通过完整性校验。") from exc
    return recipe, raw


@router.get("/recipe")
def raw_recipe():
    recipe, _ = _raw_bundle(get_record("znse")["archive_sha256"])
    return recipe


@router.get("/inputs/{key}")
def raw_input(key: Literal["spectrum", "path"]):
    _, raw = _raw_bundle(get_record("znse")["archive_sha256"])
    filename = INPUTS[key]["url"].rsplit("/", 1)[1]
    return Response(raw[key], media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, max-age=3600",
        "ETag": f'"{INPUTS[key]["sha256"]}"',
    })
