import pytest

from test_analysis_processing import sample_project
from xasweb.pro.auto_preflight import preflight
from xasweb.pro.projects import ProjectError
from xasweb.pro.workflows import run_workflow
from xasweb.pro.delivery import _comparison_tables


@pytest.mark.parametrize("controls", [None, [], {"sample": {"reference_dataset_id": "sample"}},
                                      {"absent": {}}])
def test_invalid_pair_blocks_both_entrypoints(tmp_path, controls):
    store, project = sample_project(tmp_path)
    intent = dict(task="process", dataset_ids=["sample"], guided_version=2,
                  conditions={"geometry_controls": controls})
    plan = preflight(store, project, intent)
    assert any(q["code"] == "geometry_control" and q["blocking"] for q in plan["questions"])
    with pytest.raises(ProjectError) as exc:
        run_workflow(store, project.id, intent, project.revision)
    assert exc.value.code == "geometry_control"


def test_comparison_export_uses_saved_run_only():
    comparison = dict(reference_dataset_id="ref", source_sha256="f"*64,
                      energy_axis="recorded", relationship="same_material_matched_state",
                      profile_rows=[[9000.0, 1.03, 0.99, 0.04]])
    row = dict(dataset_id="target", evidence={"geometry_comparison": comparison})
    landmarks = dict(sample={"status":"resolved","white_line_eV":11872.0},
                     references={"ref":{"status":"unresolved_peak"}})
    feature = dict(dataset_id="target", evidence=dict(measured_landmarks=landmarks,
                                                       quantification="not_established"))
    tables = list(_comparison_tables(dict(quality_assessments=[row,row,feature])))
    assert len(tables) == 2
    assert tables[0][3][0] == [9000.0,1.03,0.99,0.04,"target","ref","f"*64,
                              "same_material_matched_state","recorded"]
    assert tables[1][3][0][:4] == ["sample","target","resolved",11872.0]
    assert tables[1][3][1][3] is None
    assert list(_comparison_tables({})) == []
