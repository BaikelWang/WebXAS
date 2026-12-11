from types import SimpleNamespace as NS

from xasweb.pro.energy_axis_records import compare_component_axes


def state(**kwargs):
    return NS(metadata={'energy_axis_record': dict(basis='author_calibrated', source='doi:x',
              reference_material='Au foil', **kwargs)})


def test_cross_site_and_undocumented_scales_do_not_establish_local_environment():
    fixed=state(scale='absolute',anchor_eV=11919)
    relative=state(scale='relative',scale_id='ref-A')
    other=state(scale='relative',scale_id='ref-B')
    pp=NS(parameters=NS(energy_shift=0),calibration_id=None)
    def check(*spectra):
        return compare_component_axes(spectra,[pp]*len(spectra))
    assert check(fixed,relative,relative)=='no_common_frame'
    assert check(relative,other,other)=='no_common_frame'
    assert check(fixed,fixed,state(scale='absolute'))=='undocumented'
    assert check(relative,relative,state(scale='relative'))=='undocumented'
    assert check(fixed,fixed,fixed)=='common_absolute'
    assert check(relative,relative,relative)=='common_relative'
    altered=NS(parameters=NS(energy_shift=1.5),calibration_id=None)
    assert compare_component_axes([fixed]*3,[pp,pp,altered])=='different_processing_shifts'
