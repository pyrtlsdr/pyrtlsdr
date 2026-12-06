import ctypes
import importlib

import pytest


@pytest.fixture(autouse=True)
def librtlsdr_override():
    """Override the mocked library fixture for Osmocom integration tests."""
    return


@pytest.mark.no_overrides
def test_osmocom_library():
    from rtlsdr import librtlsdr

    wrapper = importlib.import_module('rtlsdr.librtlsdr')

    assert isinstance(librtlsdr, ctypes.CDLL)
    assert librtlsdr.rtlsdr_get_device_count() >= 0
    assert not wrapper.dithering_supported
    assert not wrapper.gpio_output_supported
    assert not wrapper.gpio_input_supported
    assert not wrapper.gpio_set_bit_supported
    assert not wrapper.gpio_get_bit_supported
    assert not wrapper.gpio_set_byte_supported
    assert not wrapper.gpio_get_byte_supported
    assert not wrapper.gpio_status_supported
    assert not wrapper.tuner_bandwidth_supported
    assert wrapper.tuner_set_bandwidth_supported
