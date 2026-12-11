import hashlib
import json

import numpy as np
from fastapi.testclient import TestClient

from xasweb import xas_library as library
from xasweb.app import app


def test_matching_checks_rights_and_excludes_own_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "EXPERIMENTS", tmp_path)
    e = np.arange(8910, 9110, 0.5)
    sample = 0.1 + 0.9 / (1.0 + np.exp(-(e - 8979) / 3))
    rows = []
    for key, mu, scope, license in [
        ("own", sample, "product", "CC0"),
        ("reference", sample + 0.03 * np.exp(-((e - 8995) / 5)**2), "product", "CC BY 4.0"),
        ("noncommercial", sample, "research_noncommercial", "CC BY-NC-SA 4.0"),
        ("invalid-public", sample, "product", "CC BY-NC-SA 4.0"),
        ("unreviewed", sample + 0.001 * np.exp(-((e - 8990) / 4)**2), "product", "CC BY 4.0"),
    ]:
        path = tmp_path / f"{key}.csv"
        np.savetxt(path, np.column_stack((e, mu)), delimiter=",", header="energy_eV,mu", comments="")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append({"id": key, "element": "Cu", "edge": "K", "scope": scope, "license": license,
                     "curve_path": path.name, "curve_sha256": digest, "raw_path": path.name, "sha256": digest})
    rows[-1]["source_reviewed"] = False
    (tmp_path / "manifest.json").write_text(json.dumps({"records": rows}))
    with TestClient(app) as client:
        url = "/api/xas-library"
        response = client.post(url + "/match",
                               files={"file": ("sample.csv", (tmp_path / "own.csv").read_bytes())},
                               data={"element": "Cu"})
        assert response.status_code == 200, response.text
        result = response.json()
        assert [item["id"] for item in result["matches"]] == ["reference"]
        assert result["self_matches"] == 1
        assert result["matches"][0]["rmse"] > 0
        assert client.get(url + "/references/unreviewed/raw").status_code == 200
        assert client.get(url + "/references/invalid-public/raw").status_code == 404
        assert client.get(url + "/references/noncommercial/raw").status_code == 404
        assert client.get(url + "/references/reference/raw").headers["X-Content-SHA256"] == rows[1]["sha256"]
        (tmp_path / "reference.csv").write_text("corrupted")
        assert client.get(url + "/references/reference/raw").status_code == 503



def test_open_rejects_sample_alias_reference_alias_and_unresolved_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "EXPERIMENTS", tmp_path)
    projects = tmp_path / "projects"
    monkeypatch.setenv("XASWEB_PROJECT_ROOT", str(projects))
    energy = np.arange(8910, 9110, 0.5)
    sample = 0.1 + 0.9 / (1.0 + np.exp(-(energy - 8979) / 3))
    independent = sample + 0.03 * np.exp(-((energy - 8995) / 5)**2)
    records = []
    for key, signal, state in (
        ("sample", sample, "metal_label"),
        ("reference", independent, "metal_label"),
        ("reference-alias", 2 * independent + 0.1, "metal_label"),
        ("unknown", independent, "unknown"),
    ):
        path = tmp_path / f"{key}.csv"
        np.savetxt(path, np.column_stack((energy, signal)), delimiter=",", header="energy_eV,mu", comments="")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        records.append({
            "id": key, "element": "Cu", "edge": "K", "scope": "product", "license": "CC0",
            "phase_status": state, "curve_path": path.name, "curve_sha256": digest,
        })
    (tmp_path / "manifest.json").write_text(json.dumps({"records": records}))
    original = (tmp_path / "sample.csv").read_bytes()
    reformatted = b"# same measurements with a different file hash\n" + original
    with TestClient(app) as client:
        for payload, keys, message in (
            (original, ["sample"], "同一条谱"),
            (reformatted, ["sample"], "同一条谱"),
            (original, ["reference", "reference-alias"], "重复记录"),
            (original, ["unknown"], "身份尚未确认"),
        ):
            result = client.post("/api/xas-library/open", files={"file": ("unknown.csv", payload)},
                                 data={"element": "Cu", "reference_ids": keys})
            assert result.status_code == 422, result.text
            assert message in result.json()["detail"]
        assert not projects.exists() or not list(projects.iterdir())
        result = client.post("/api/xas-library/open", files={"file": ("sample.csv", original)},
                             data={"element": "Cu", "reference_ids": ["reference"]})
        assert result.status_code == 201, result.text
        assert (projects / result.json()["project_id"]).is_dir()


def test_theory_only_registered_public_assets_can_download(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "THEORY", tmp_path)
    path = tmp_path / "comparison.csv"
    path.write_text("energy_eV,experiment,theory")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path / "theory-catalog.json").write_text(json.dumps({"cases": [{
        "id": "cu-metal", "label": "Cu", "public_assets": {
            "curve_csv": {"path": path.name, "sha256": digest},
            "invalid": {"path": "../hidden.zip", "sha256": digest},
        }, "engine_log": "private/hidden.log",
    }]}))
    with TestClient(app) as client:
        url = "/api/xas-library/theory/cu-metal/"
        response = client.get(url + "curve_csv")
        assert response.status_code == 200
        assert response.headers["X-Content-SHA256"] == digest
        assert client.get(url + "invalid").status_code == 404
        assert client.get(url + "engine_log").status_code == 404
