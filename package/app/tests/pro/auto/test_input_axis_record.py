import csv
import io
import json
from zipfile import ZipFile

from test_analysis_processing import sample_project
from xasweb.pro.delivery import build_delivery
from xasweb.pro.energy_axis_records import recorded_axes
from xasweb.pro.workflows import run_workflow


def test_input_calibration_declaration_is_frozen_and_applied_only_as_metadata(tmp_path):
    store, project = sample_project(tmp_path)
    ds = project.datasets[0]
    ds.metadata['energy_axis_record'] = dict(basis='author_calibrated', reference_material='Fe foil',
                                              anchor_eV=7112., applied_shift_eV=0.0,
                                              source='archive/one', note='same scan')
    project = store.save(project, project.revision)
    run = run_workflow(store, project.id, dict(task='process',dataset_ids=['sample'],guided_version=2),
                       project.revision)
    assert run['state'] == 'succeeded'
    axis = run['provenance']['input_energy_axes']['sample']
    assert axis['raw_sha256'] == ds.raw_file.sha256 and axis['input_revision'] == project.revision
    project = store.read(project.id)
    pp = next(p for p in project.processing if p.id == run['processing_ids'][0])
    original_e0 = pp.parameters.e0
    project.datasets[0].metadata['energy_axis_record'].update(source='archive/two',applied_shift_eV=20.)
    project = store.save(project,project.revision)
    new = run_workflow(store,project.id,dict(task='process',dataset_ids=['sample'],guided_version=2),
                       project.revision)
    assert new['provenance']['input_energy_axes']['sample']['applied_shift_eV'] == 20.
    assert next(p for p in store.read(project.id).processing if p.id==new['processing_ids'][0]).parameters.e0 == original_e0
    with ZipFile(io.BytesIO(build_delivery(store,project.id,run['id'],style={'formats':['png'],'dpi':300},
                                            presentation='individual',figure_families=['F02']))) as archive:
        path = 'tables/input-energy-axes.csv'
        assert path in archive.read('README.html').decode()
        rows = list(csv.DictReader(io.StringIO(archive.read(path).decode('utf-8-sig'))))
        assert rows[0]['source'] == 'archive/one' and float(rows[0]['applied_shift_eV']) == 0.
        archived = json.loads(archive.read('project/workflow.json'))
        assert archived['provenance']['input_energy_axes']['sample'] == axis


def test_unrecorded_axis_is_never_treated_as_calibrated(tmp_path):
    _, project = sample_project(tmp_path)
    hashes = {'sample':project.datasets[0].raw_file.sha256}
    assert recorded_axes(project, hashes, 0) == {}
    project.datasets[0].metadata['energy_axis_record'] = dict(basis='as_recorded', anchor_eV=True,
                                                             applied_shift_eV='0', source='logbook')
    record = recorded_axes(project, hashes, 0)['sample']
    assert 'anchor_eV' not in record and 'applied_shift_eV' not in record
    assert record['basis'] == 'as_recorded'
