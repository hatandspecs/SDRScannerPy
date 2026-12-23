"""Which SoapySDR driver modules this scanner can load.

A radio reaches the scanner through a SoapySDR module, one per kind of
radio. Run from a conda environment, the modules are the environment's
own. Run from the AppImage, they are the computer's: AppRun points
SoapySDR at the system's module folders (SOAPY_SDR_PLUGIN_PATH), so a
radio whose driver is installed on the computer shows up in the Radio
list. This module says what was found there and why a module did not
load, for the page's Radio list and for `--check`.

Loading a module does not open or list a radio.
"""
import os

# SoapySDR driver name -> the radios it serves here. Drivers not named
# (uhd, airspyhf, audio, remote, ...) load, but the scanner has no profile
# for their radios.
RADIOS = {
    "sdrplay": "SDRplay RSPs",
    "rtlsdr": "RTL-SDR",
    "airspy": "Airspy R2, Mini",
    "hackrf": "HackRF One",
    "lime": "LimeSDR",
    "plutosdr": "ADALM-Pluto",
    "bladerf": "bladeRF",
}

# What a load error usually means, by a piece of its text.
HINTS = (
    ("libsdrplay_api", "SDRplay's API is not installed: install it from sdrplay.com"),
    ("GLIBCXX", "the module needs a newer C++ library than the one loaded"),
    ("librtlsdr", "the RTL-SDR library is missing: install the distribution's rtl-sdr package"),
)


def _soapy():
    import soapy_env  # noqa: F401  (driver path and quiet logging, before SoapySDR)
    import SoapySDR
    return SoapySDR


def modules(soapy=None):
    """One dict per module file SoapySDR finds: path, drivers (the driver
    names it registered), version, and error (empty when it loaded)."""
    soapy = soapy or _soapy()
    out = []
    for path in soapy.listModules():
        err = soapy.loadModule(path)
        if err.endswith("already loaded"):
            err = ""
        drivers = sorted(dict(soapy.getLoaderResult(path))) if not err else []
        out.append(dict(path=path, drivers=drivers, error=err,
                        version=soapy.getModuleVersion(path) if not err else ""))
    return out


def usable(mods):
    """The driver names, among the modules loaded, that serve a radio the
    scanner has a profile for."""
    return sorted({d for m in mods for d in m["drivers"] if d in RADIOS})


def hint(error):
    return next((h for key, h in HINTS if key in error), "")


def radio_list_note(mods):
    """What the page's empty Radio list says, when the reason is that no
    driver loaded rather than that no radio is plugged in. Empty when a
    usable driver is there."""
    if usable(mods):
        return ""
    return "No radio driver found"


# Where distributions put modules for a newer SoapySDR ABI (Arch ships
# 0.9), which this build's SoapySDR 0.8 cannot load.
OTHER_ABI_DIRS = ("/usr/lib/SoapySDR/modules0.9", "/usr/lib64/SoapySDR/modules0.9",
                  "/usr/local/lib/SoapySDR/modules0.9", "/usr/local/lib64/SoapySDR/modules0.9")


def other_abi(dirs=OTHER_ABI_DIRS):
    """Folders of SoapySDR 0.9 modules on this computer that hold any."""
    return [d for d in dirs if os.path.isdir(d) and os.listdir(d)]


def report(mods, search_paths=(), newer=None):
    """The --check text: where SoapySDR looked, each module and what it
    serves or why it failed, and what to do when nothing usable loaded."""
    lines = ["SoapySDR looks for radio drivers in:"]
    # The scanner's own folder (empty in the AppImage, by design) is not
    # worth a line when it is not there.
    import sys
    lines += [f"  {p}{'' if os.path.isdir(p) else '  (not there)'}" for p in search_paths
              if os.path.isdir(p) or not p.startswith(sys.prefix)]
    lines.append("")
    if not mods:
        lines.append("No driver modules found.")
    for m in mods:
        name = os.path.basename(m["path"])
        if m["error"]:
            h = hint(m["error"])
            lines.append(f"  {name}: did not load: {m['error']}" + (f"\n      ({h})" if h else ""))
        else:
            served = ", ".join(f"{d} ({RADIOS[d]})" if d in RADIOS else f"{d} (not used here)"
                               for d in m["drivers"]) or "no drivers"
            lines.append(f"  {name}: {served}" + (f", version {m['version']}" if m["version"] else ""))
    lines.append("")
    use = usable(mods)
    if use:
        lines.append("Radios this scanner can open: " + "; ".join(RADIOS[d] for d in use))
    else:
        lines.append("No driver for a radio this scanner supports loaded. Install the radio's "
                     "own driver and its SoapySDR module first (the README's Install, step 1), "
                     "then start the scanner again.")
    newer = other_abi() if newer is None else newer
    if newer:
        lines.append("")
        lines.append("Modules for SoapySDR 0.9 are installed (" + ", ".join(newer) + "). This "
                     "scanner uses SoapySDR 0.8 and cannot load them; on such a system, install "
                     "it from a git clone (the README's Method 2).")
    return "\n".join(lines)


def main():
    soapy = _soapy()
    mods = modules(soapy)
    print(report(mods, soapy.listSearchPaths()))
    return 0 if usable(mods) else 1


if __name__ == "__main__":
    raise SystemExit(main())
