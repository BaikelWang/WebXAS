import pytest
from types import SimpleNamespace
from xasweb.pro.auto_processing import resolve_input_mapping
from xasweb.models import Mapping
from xasweb.pro.projects import ProjectError
dataset=SimpleNamespace(id='ds_test',metadata={},kind='mu',mapping=Mapping())
tests=[
 ('# energy_eV It I0','transmission',1,2,'eV'),('# energy_keV I0 It','transmission',2,1,'keV'),
 ('# It,energy[keV],I0','transmission',0,2,'keV'),('# energy(eV) IF I0','fluorescence',1,2,'eV'),
 ('# energy_eV mu','mu',1,0,'eV'),('# energy_eV It IF I0','mapping_ambiguous_signal'),
 ('# energy_eV It I0\n# energy_eV I0 It','mapping_ambiguous'),('# energy_eV It It','mapping_ambiguous'),
 ('# energy It I0','mapping_ambiguous'),('# energy_eV I0','mapping_requires_confirmation'),
 ('# energy_eV normalized','mapping_requires_confirmation'),('# energy_eV mu I0','mapping_requires_confirmation'),
 ('# Column.1: energy keV\n# Column.2: It\n# Column.3: I0\n# energy_eV It I0','mapping_ambiguous'),
 ('# energy_eV It IF I0\n# measurement mode: transmission','transmission',1,3,'eV'),
 ('# Column.1: energy eV\n# Column.2: It\n# Column.3: I0','transmission',1,2,'eV')]
@pytest.mark.parametrize('declaration',tests)
def test_named_table_mapping(declaration):
 h,want,*other=declaration
 width=3 if h.startswith('# Column.') else len(h.splitlines()[0].removeprefix('# ').replace(',',' ').split())
 raw=h+'\n'+'\n'.join(' '.join([str(7000+j)]+['1']*(width-1)) for j in range(64))
 try:
  m,source,_=resolve_input_mapping(raw,dataset); got=(m.mode,m.signal,m.reference,m.energy_unit)
 except ProjectError as e: got=(e.code,)
 assert got==(want,*other), (declaration,got)
