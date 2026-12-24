"""dsd_neo.py: dsd-neo comes from its own release at install time, checked
against the pinned SHA-256, and is unpacked with a wrapper. No network: a
fake AppImage (a shell script answering --appimage-extract) stands in for
the download. Also the pins the fetch script reads, and the build's
license collector."""
import hashlib
import json
import os
import subprocess
import sys

import pytest

import dsd_neo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FAKE = b"""#!/bin/sh
[ "$1" = "--appimage-extract" ] || exit 2
mkdir -p squashfs-root/usr/bin
cat > squashfs-root/AppRun <<'EOS'
#!/bin/sh
echo "Usage: dsd-neo [options] LD_PRELOAD=${LD_PRELOAD:-none}"
EOS
chmod 700 squashfs-root squashfs-root/usr squashfs-root/usr/bin
chmod 755 squashfs-root/AppRun
"""


@pytest.fixture
def fake(monkeypatch):
    """Pin the fake AppImage's digest for this architecture, and count fetches."""
    monkeypatch.setitem(dsd_neo.SHA256, "x86_64", hashlib.sha256(FAKE).hexdigest())
    calls = []

    def fetch(url, dest, body=FAKE):
        calls.append(url)
        with open(dest, "wb") as fh:
            fh.write(body)
    fetch.calls = calls
    return fetch


def test_install_writes_wrapper_stamp_and_source_note(tmp_path, fake):
    folder = tmp_path / "dsd-neo"
    w = dsd_neo.install(folder=str(folder), fetch=fake, a="x86_64", out=lambda *a: None)
    assert w == str(folder / "dsd-neo")
    assert fake.calls == [dsd_neo.url("x86_64")]
    assert fake.calls[0].startswith("https://github.com/arancormonk/dsd-neo/releases/download/")
    assert (folder / "VERSION").read_text().split() == [dsd_neo.VERSION, dsd_neo.SHA256["x86_64"]]
    assert "not part of SDRScannerPy" in (folder / "SOURCE.txt").read_text()
    assert os.access(w, os.X_OK)
    # the unpacked folders are readable by whoever runs the scanner
    assert os.stat(folder / "dsd-neo.AppDir" / "usr").st_mode & 0o055 == 0o055
    # no AppImage is left behind: only the unpacked copy
    assert not list(tmp_path.rglob("*.AppImage"))
    r = subprocess.run([w, "-h"], capture_output=True, text=True,
                       env=dict(os.environ, LD_PRELOAD="", SDRSCANNERPY_LD_PRELOAD="x"))
    assert "Usage: dsd-neo" in r.stdout and "LD_PRELOAD=none" in r.stdout


def test_wrapper_restores_a_preload_the_user_had(tmp_path, fake):
    w = dsd_neo.install(folder=str(tmp_path / "d"), fetch=fake, a="x86_64", out=lambda *a: None)
    r = subprocess.run([w], capture_output=True, text=True,
                       env=dict(os.environ, SDRSCANNERPY_LD_PRELOAD="x",
                                SDRSCANNERPY_SAVED_LD_PRELOAD="libmine.so", LD_PRELOAD="libstdc++.so.6"))
    assert "LD_PRELOAD=libmine.so" in r.stdout


def test_already_installed_is_not_downloaded_again(tmp_path, fake):
    folder = str(tmp_path / "dsd-neo")
    dsd_neo.install(folder=folder, fetch=fake, a="x86_64", out=lambda *a: None)
    said = []
    dsd_neo.install(folder=folder, fetch=fake, a="x86_64", out=said.append)
    assert len(fake.calls) == 1 and "already installed" in said[0]


def test_checksum_mismatch_installs_nothing_and_keeps_the_old_install(tmp_path, fake):
    folder = tmp_path / "dsd-neo"
    dsd_neo.install(folder=str(folder), fetch=fake, a="x86_64", out=lambda *a: None)
    (folder / "VERSION").write_text("older\n")          # force a reinstall
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        dsd_neo.install(folder=str(folder), fetch=lambda u, d: fake(u, d, FAKE + b"#"),
                        a="x86_64", out=lambda *a: None)
    assert (folder / "dsd-neo").exists() and (folder / "VERSION").read_text() == "older\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dsd-neo"]     # temp folder cleaned


def test_download_failure_and_unpinned_architecture(tmp_path, fake):
    def fail(u, d):
        raise OSError("no network")
    with pytest.raises(RuntimeError, match="could not download"):
        dsd_neo.install(folder=str(tmp_path / "d"), fetch=fail, a="x86_64", out=lambda *a: None)
    with pytest.raises(RuntimeError, match="no Linux build pinned"):
        dsd_neo.install(folder=str(tmp_path / "d"), fetch=fake, a="riscv64", out=lambda *a: None)
    assert not fake.calls and not (tmp_path / "d").exists()


def test_uninstall(tmp_path, fake):
    folder = tmp_path / "dsd-neo"
    dsd_neo.install(folder=str(folder), fetch=fake, a="x86_64", out=lambda *a: None)
    dsd_neo.uninstall(folder=str(folder), out=lambda *a: None)
    assert not folder.exists()
    dsd_neo.uninstall(folder=str(folder), out=lambda *a: None)      # twice is fine


def test_binary_order(tmp_path, monkeypatch):
    monkeypatch.setattr(dsd_neo, "CHECKOUT_BINARY", str(tmp_path / "none"))
    monkeypatch.setattr(dsd_neo, "INSTALL_DIR", str(tmp_path / "inst"))
    monkeypatch.delenv("SDRSCANNERPY_DSD_NEO", raising=False)
    # installed_binary's default was bound at import; binary() calls it with none
    monkeypatch.setattr(dsd_neo, "installed_binary", lambda folder=str(tmp_path / "inst"):
                        os.path.join(folder, "dsd-neo"))
    assert dsd_neo.binary() == str(tmp_path / "inst" / "dsd-neo")
    (tmp_path / "none").write_text("")
    assert dsd_neo.binary() == str(tmp_path / "none")
    monkeypatch.setenv("SDRSCANNERPY_DSD_NEO", "/opt/dsd-neo")
    assert dsd_neo.binary() == "/opt/dsd-neo"


def test_fetch_script_reads_the_same_pins():
    pins = os.path.join(ROOT, "sdrscannerpy", "dsd_neo.py")
    for a, digest in dsd_neo.SHA256.items():
        sha = subprocess.run(["sed", "-n", f's/^    "{a}": "\\([0-9a-f]\\{{64\\}}\\)",$/\\1/p', pins],
                             capture_output=True, text=True, check=True).stdout.strip()
        assert sha == digest
    v = subprocess.run(["sed", "-n", 's/^VERSION = "\\(.*\\)"$/\\1/p', pins],
                       capture_output=True, text=True, check=True).stdout.strip()
    assert v == dsd_neo.VERSION
    script = open(os.path.join(ROOT, "tools", "fetch_dsd_neo.sh")).read()
    assert "PINS=dsd_neo.py" in script        # it runs from sdrscannerpy/
    assert """sed -n 's/^VERSION = "\\(.*\\)"$/\\1/p' "$PINS\"""" in script
    assert """sed -n "s/^    \\"$ARCH\\": \\"\\([0-9a-f]\\{64\\}\\)\\",$/\\1/p" "$PINS\"""" in script


def test_collect_conda_licenses(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import collect_conda_licenses as c
    finally:
        sys.path.pop(0)
    prefix, pkgs = tmp_path / "usr", tmp_path / "pkgs"
    (prefix / "conda-meta").mkdir(parents=True)

    def pkg(name, license, files=(), lic_files=()):
        d = pkgs / f"{name}-1.0-0"
        (d / "info" / "licenses").mkdir(parents=True)
        for f in lic_files:
            (d / "info" / "licenses" / f).write_text(f"{name} license")
        for f in files:
            (prefix / f).parent.mkdir(parents=True, exist_ok=True)
            (prefix / f).write_text("x")
        (prefix / "conda-meta" / f"{name}-1.0-0.json").write_text(json.dumps(dict(
            name=name, version="1.0", license=license, files=list(files),
            extracted_package_dir=str(d), url=f"https://conda.anaconda.org/conda-forge/{name}")))
    pkg("numpy", "BSD-3-Clause", ["lib/numpy.so"], ["LICENSE.txt"])
    pkg("libgcc", "GPL-3.0-only WITH GCC-exception-3.1", ["share/licenses/gcc-libs/RUNTIME.LIBRARY.EXCEPTION"])
    pkg("python_abi", "BSD-3-Clause")                         # a metapackage
    pkg("libsqlite", "blessing", ["lib/libsqlite3.so"])        # public domain
    dest = tmp_path / "out"
    index, missing = c.collect(str(prefix), str(dest))
    assert missing == []
    assert (dest / "numpy" / "LICENSE.txt").read_text() == "numpy license"
    text = (dest / "INDEX.txt").read_text()
    assert "usr/share/licenses/gcc-libs/RUNTIME.LIBRARY.EXCEPTION" in text
    assert "a metapackage" in text and "public domain" in text
    pkg("mystery", "MIT", ["lib/mystery.so"])                  # no notices anywhere
    assert c.collect(str(prefix), str(dest))[1] == ["mystery 1.0"]
    assert c.main(["x", str(prefix), str(tmp_path / "out2")]) == 1
