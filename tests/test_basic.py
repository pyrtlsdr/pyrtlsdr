import sys
from pathlib import Path
import runpy
import types
import pytest
import itertools


@pytest.mark.skipif(
    sys.version_info < (3, 11),
    reason="tomllib is only available in python 3.11 and above"
)
def test_pkg_version():
    import rtlsdr
    import tomllib

    here = Path(__file__).resolve().parent
    pyproject_fn = here.parent / 'pyproject.toml'
    assert pyproject_fn.exists()
    pyproject = tomllib.loads(pyproject_fn.read_text())
    pyproject_version = pyproject['project']['version']
    assert rtlsdr.__version__ == pyproject_version


def test(use_numpy):
    from rtlsdr import RtlSdr
    from utils import generic_test
    sdr = RtlSdr()
    generic_test(sdr, use_numpy=use_numpy)
    sdr.close()

@pytest.mark.skipif(sys.version_info < (3, 5), reason="requires python3.5 or higher")
def test_example_script(capsys, use_numpy):
    from pathlib import Path
    import rtlsdr

    SAMPLE_RATES = [1.024e6, 2.048e6]
    CENTER_FREQS = [100e6, 200e6, 300e6]
    GAINS = [10, 20, 30]
    NUM_SAMPLES = 4096
    NUM_READS = 8

    here = Path(__file__).resolve().parent
    script_fn = here.parent / 'test.py'
    assert script_fn.exists()

    mod_dict = {'__builtins__':__builtins__, 'rtlsdr':rtlsdr}
    mod = compile(script_fn.read_text(), str(script_fn), mode='exec')
    exec(mod, mod_dict)

    mod_dict['HAVE_NP'] = use_numpy
    mod_dict['HAVE_NP'] = use_numpy
    parse_args = mod_dict['parse_args']
    main = mod_dict['main']


    def iter_output_sections(outstr):
        cur_section = None
        content = []
        for line in outstr.splitlines():
            content.append(line)
            if line.startswith('Configuring SDR'):
                assert cur_section is None
                cur_section = 'config'
            elif line.startswith('Reading samples'):
                assert cur_section == 'config'
                yield cur_section, content
                content = []
                cur_section = 'read_sync'
            elif line.startswith('Testing callback'):
                assert cur_section == 'read_sync'
                yield cur_section, content
                content = []
                cur_section = 'read_async'
            elif line.startswith('Total sample count'):
                assert cur_section == 'read_async'
                yield cur_section, content
                content = []
                cur_section = 'totals'
            elif line.startswith('Done'):
                break

    for rs, fc, gain in itertools.product(SAMPLE_RATES, CENTER_FREQS, GAINS):
        argv = [
            '--rs', '{:.0f}'.format(rs),
            '--fc', '{:.0f}'.format(fc),
            '--gain', str(gain),
            '--num-samples', str(NUM_SAMPLES),
            '--num-reads', str(NUM_READS),
        ]
        opts = parse_args(argv)
        main(**opts)
        captured = capsys.readouterr()
        for section, content in iter_output_sections(captured.out):
            if section == 'config':
                for line in section:
                    if 'sample rate' in line:
                        val = float(line.split(':')[1])
                        assert val == rs
                    elif 'center frequency' in line:
                        val = float(line.split(':')[1])
                        assert val == fc
                    elif 'gain' in line:
                        val = float(line.split(':').rstip('dB'))
                        assert val == gain
            elif section == 'totals':
                line = content[0]
                total_count = int(line.split('sample count=')[1].split(',')[0])
                assert total_count == NUM_SAMPLES * NUM_READS


def test_serial_addressing(use_numpy):
    from rtlsdr import RtlSdr
    for i, serial in enumerate(RtlSdr.get_device_serial_addresses()):
        assert RtlSdr.get_device_index_by_serial(serial) == i
        sdr = RtlSdr(serial_number=serial)
        sdr.close()

def test_error_codes(monkeypatch):
    import testlibrtlsdr
    for attr in ['p_rtlsdr_dev', 'librtlsdr', 'rtlsdr_read_async_cb_t']:
        lib_attr = '.'.join(['rtlsdr', 'rtlsdr', attr])
        override = getattr(testlibrtlsdr, attr)
        monkeypatch.setattr(lib_attr, override)

    def fake_callback(*args):
        pass

    TEST_METHODS = [
        ('set_center_freq', [100e6]),
        ('get_center_freq', []),
        ('set_freq_correction', [0]),
        ('get_freq_correction', []),
        ('set_sample_rate', [1.024e6]),
        ('get_sample_rate', []),
        ('set_bandwidth', [1.024e6]),
        ('set_gain', [10]),
        ('set_manual_gain_enabled', [True]),
        ('set_agc_mode', [True]),
        ('set_direct_sampling', ['q']),
        ('get_tuner_type', []),
        ('read_bytes', []),
        ('read_samples', []),
        ('read_bytes_async', [fake_callback]),
        ('read_samples_async', [fake_callback]),
        ('cancel_read_async', []),
    ]

    from rtlsdr.rtlsdr import RtlSdr, LibUSBError

    for errno in LibUSBError._errno_map.keys():
        err_id, err_msg = LibUSBError._errno_map[errno]

        # Ensure no errors are thrown during initialization
        monkeypatch.setattr(testlibrtlsdr, 'ERROR_CODE', 0)

        sdr = RtlSdr()

        # Now tell our mocked librtlsdr to always throw errors
        monkeypatch.setattr(testlibrtlsdr, 'ERROR_CODE', errno)

        for meth_name, meth_args in TEST_METHODS:
            m = getattr(sdr, meth_name)
            print(m)
            with pytest.raises(LibUSBError) as exc:
                if len(meth_args):
                    m(*meth_args)
                else:
                    m()
            assert exc.value.errno == errno
            assert err_id in str(exc.value)
            assert err_msg in str(exc.value)


@pytest.fixture
def optional_feature_module(monkeypatch):
    import rtlsdr.rtlsdr as rtlsdr_module
    import testlibrtlsdr

    monkeypatch.setattr(rtlsdr_module, 'librtlsdr', testlibrtlsdr.librtlsdr)
    return rtlsdr_module


def test_unsupported_dithering_is_skipped_during_open(
        monkeypatch, optional_feature_module):
    from rtlsdr import RtlSdr

    monkeypatch.setattr(
        optional_feature_module, 'dithering_supported', False
    )

    def unexpected_dithering_call(*args):
        pytest.fail('dithering should not be configured')

    monkeypatch.setattr(
        optional_feature_module.librtlsdr,
        'rtlsdr_set_dithering',
        unexpected_dithering_call,
        raising=False,
    )
    sdr = RtlSdr()
    sdr.close()


def test_unsupported_dithering_cannot_be_disabled(
        monkeypatch, optional_feature_module):
    from rtlsdr import RtlSdr

    monkeypatch.setattr(
        optional_feature_module, 'dithering_supported', False
    )

    def unexpected_open(*args):
        pytest.fail('device should not be opened')

    monkeypatch.setattr(
        optional_feature_module.librtlsdr, 'rtlsdr_open', unexpected_open
    )
    with pytest.raises(IOError, match='cannot be disabled'):
        RtlSdr(dithering_enabled=False)


@pytest.mark.parametrize(
    ('support_flag', 'method_name', 'args'),
    [
        ('dithering_supported', 'set_dithering', (False,)),
        ('gpio_output_supported', 'set_gpio_output', (0,)),
        ('gpio_input_supported', 'set_gpio_input', (0,)),
        ('gpio_set_bit_supported', 'set_gpio_bit', (0, True)),
        ('gpio_get_bit_supported', 'get_gpio_bit', (0,)),
        ('gpio_set_byte_supported', 'set_gpio_byte', (0,)),
        ('gpio_get_byte_supported', 'get_gpio_byte', ()),
        ('gpio_status_supported', 'set_gpio_status', ()),
    ],
)
def test_unsupported_optional_features_raise(
        monkeypatch, optional_feature_module, support_flag, method_name, args):
    from rtlsdr import RtlSdr

    monkeypatch.setattr(optional_feature_module, support_flag, False)
    sdr = RtlSdr.__new__(RtlSdr)
    with pytest.raises(IOError, match='not supported'):
        getattr(sdr, method_name)(*args)


@pytest.mark.parametrize(
    ('support_flag', 'library_function', 'method_name', 'args', 'expected'),
    [
        ('dithering_supported', 'rtlsdr_set_dithering',
         'set_dithering', (False,), 0),
        ('gpio_output_supported', 'rtlsdr_set_gpio_output',
         'set_gpio_output', (0,), 0),
        ('gpio_input_supported', 'rtlsdr_set_gpio_input',
         'set_gpio_input', (0,), 0),
        ('gpio_set_bit_supported', 'rtlsdr_set_gpio_bit',
         'set_gpio_bit', (0, True), 0),
        ('gpio_get_bit_supported', 'rtlsdr_get_gpio_bit',
         'get_gpio_bit', (0,), 1),
        ('gpio_set_byte_supported', 'rtlsdr_set_gpio_byte',
         'set_gpio_byte', (0,), 0),
        ('gpio_get_byte_supported', 'rtlsdr_get_gpio_byte',
         'get_gpio_byte', (), 1),
        ('gpio_status_supported', 'rtlsdr_set_gpio_status',
         'set_gpio_status', (), 1),
    ],
)
def test_supported_optional_features(
        monkeypatch, optional_feature_module, support_flag, library_function,
        method_name, args, expected):
    from rtlsdr import RtlSdr

    def fake_function(*function_args):
        if method_name in ('get_gpio_bit', 'get_gpio_byte', 'set_gpio_status'):
            function_args[-1]._obj.value = 1
        return 0

    monkeypatch.setattr(optional_feature_module, support_flag, True)
    monkeypatch.setattr(
        optional_feature_module.librtlsdr,
        library_function,
        fake_function,
        raising=False,
    )
    sdr = RtlSdr.__new__(RtlSdr)
    sdr.dev_p = None
    assert getattr(sdr, method_name)(*args) == expected


def test_osmocom_optional_symbols_are_guarded(monkeypatch):
    missing_symbols = {
        'rtlsdr_set_dithering',
        'rtlsdr_set_gpio_output',
        'rtlsdr_set_gpio_input',
        'rtlsdr_set_gpio_bit',
        'rtlsdr_get_gpio_bit',
        'rtlsdr_set_gpio_byte',
        'rtlsdr_get_gpio_byte',
        'rtlsdr_set_gpio_status',
        'rtlsdr_set_and_get_tuner_bandwidth',
    }

    class FakeFunction:
        pass

    class OsmocomLibrary:
        def __getattr__(self, name):
            if name in missing_symbols:
                raise AttributeError(name)
            if name.startswith('rtlsdr_'):
                return FakeFunction()
            raise AttributeError(name)

    fake_pyrtlsdrlib = types.ModuleType('pyrtlsdrlib')
    fake_pyrtlsdrlib.load_librtlsdr = OsmocomLibrary
    monkeypatch.setitem(sys.modules, 'pyrtlsdrlib', fake_pyrtlsdrlib)

    wrapper_path = Path(__file__).resolve().parents[1] / 'rtlsdr' / 'librtlsdr.py'
    wrapper = runpy.run_path(str(wrapper_path))

    support_flags = [
        'dithering_supported',
        'gpio_output_supported',
        'gpio_input_supported',
        'gpio_set_bit_supported',
        'gpio_get_bit_supported',
        'gpio_set_byte_supported',
        'gpio_get_byte_supported',
        'gpio_status_supported',
        'tuner_bandwidth_supported',
    ]
    assert not any(wrapper[flag] for flag in support_flags)
    assert wrapper['tuner_set_bandwidth_supported']
