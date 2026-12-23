"""The driver report (drivers.py) behind --check and the page's empty Radio
list, against a stand-in for SoapySDR's module loader. No hardware, no
modules loaded.

    cd ~/git_repos/SDRScannerPy && ~/.conda/envs/sdrplay_rspduo/bin/python -m pytest -q tests/test_drivers.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "sdrscannerpy"))
import drivers  # noqa: E402


class FakeSoapy:
    """listModules, loadModule, getLoaderResult and getModuleVersion, from a
    table of path -> (error, drivers, version)."""

    def __init__(self, table):
        self.table = table
        self.loaded = set()

    def listModules(self):
        return list(self.table)

    def loadModule(self, path):
        err = self.table[path][0]
        if err:
            return err
        if path in self.loaded:
            return f"{path} already loaded"
        self.loaded.add(path)
        return ""

    def getLoaderResult(self, path):
        return {d: "" for d in self.table[path][1]}

    def getModuleVersion(self, path):
        return self.table[path][2]


RTL = "/usr/lib64/SoapySDR/modules0.8/librtlsdrSupport.so"
PLAY = "/usr/local/lib64/SoapySDR/modules0.8/libsdrPlaySupport.so"
UHD = "/usr/lib64/SoapySDR/modules0.8/libuhdSupport.so"


def test_modules_that_load_name_their_drivers_and_a_loaded_one_is_not_an_error():
    soapy = FakeSoapy({RTL: ("", ["rtlsdr"], "0.3.3"), UHD: ("", ["uhd"], "0.4.1")})
    soapy.loaded.add(RTL)                       # enumeration loaded it first
    mods = drivers.modules(soapy)
    assert [m["error"] for m in mods] == ["", ""]
    assert drivers.usable(mods) == ["rtlsdr"]   # uhd loads, but no profile uses it
    assert drivers.radio_list_note(mods) == ""


def test_a_module_that_fails_says_why_and_what_to_install():
    err = "dlopen() failed: libsdrplay_api.so.3: cannot open shared object file"
    mods = drivers.modules(FakeSoapy({PLAY: (err, [], "")}))
    assert drivers.usable(mods) == []
    assert drivers.radio_list_note(mods) == "No radio driver found"
    text = drivers.report(mods, ["/usr/local/lib64/SoapySDR/modules0.8"], newer=[])
    assert "did not load" in text and "SDRplay's API is not installed" in text
    assert "No driver for a radio this scanner supports loaded" in text


def test_no_modules_at_all_is_reported_with_where_it_looked(tmp_path):
    text = drivers.report([], [str(tmp_path), "/nowhere/modules0.8"], newer=[])
    assert "No driver modules found." in text
    assert f"  {tmp_path}\n" in text + "\n"
    assert "/nowhere/modules0.8  (not there)" in text


def test_the_radios_found_are_listed_by_kind():
    mods = drivers.modules(FakeSoapy({RTL: ("", ["rtlsdr"], "0.3.3"),
                                      PLAY: ("", ["sdrplay"], "0.5.2")}))
    text = drivers.report(mods, [], newer=[])
    assert text.endswith("Radios this scanner can open: RTL-SDR; SDRplay RSPs")


def test_modules_for_a_newer_soapysdr_point_at_a_git_install(tmp_path):
    newer = tmp_path / "modules0.9"
    newer.mkdir()
    assert drivers.other_abi([str(newer)]) == []          # empty: nothing to say
    (newer / "librtlsdrSupport.so").write_bytes(b"")
    assert drivers.other_abi([str(newer)]) == [str(newer)]
    text = drivers.report([], [], newer=[str(newer)])
    assert "SoapySDR 0.9" in text and "Method 2" in text
