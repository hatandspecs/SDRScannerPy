#!/usr/bin/env python3
"""SDRScannerPy.AppImage --self-test: check that the AppImage's parts work
on this computer, without a radio. The release build runs it on every
AppImage before publishing.

Checks, in order: the Python packages import; SoapySDR's core loads and
reports where it looks for drivers; the YAMNet model loads into its
interpreter; a certificate bundle for HTTPS is found; dsd-neo installs
from its own release, as --install-desktop installs it, into a temporary
folder, and runs (this one needs the network); the scanner serves its
page on simulated stations. Radio drivers
are reported, not required: a build machine has none. Exits 0 when every
check passes.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

SHARE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(SHARE, "sdrscannerpy")
sys.path.insert(0, APP)
failed = []


def check(name, fn):
    try:
        detail = fn()
        print(f"ok    {name}" + (f": {detail}" if detail else ""), flush=True)
    except Exception as e:  # noqa: BLE001  (every failure is reported, then the next check runs)
        failed.append(name)
        print(f"FAIL  {name}: {type(e).__name__}: {e}", flush=True)


def packages():
    import aiohttp
    import numpy
    import scipy.signal  # noqa: F401
    return f"Python {sys.version.split()[0]}, numpy {numpy.__version__}, aiohttp {aiohttp.__version__}"


def soapy():
    import drivers
    import SoapySDR
    mods = drivers.modules()
    print("      " + drivers.report(mods, SoapySDR.listSearchPaths()).replace("\n", "\n      "))
    return f"SoapySDR {SoapySDR.getLibVersion()}, {len(mods)} driver module(s) on this computer"


def yamnet():
    from ai_edge_litert.interpreter import Interpreter
    path = os.path.join(APP, "models", "yamnet.tflite")
    it = Interpreter(model_path=path)
    it.allocate_tensors()
    return f"{len(it.get_output_details())} outputs"


def certificates():
    """HTTPS needs a certificate bundle that exists here (AppRun sets
    SSL_CERT_FILE), not the build machine's path compiled into OpenSSL."""
    import ssl
    f = os.environ.get("SSL_CERT_FILE") or ssl.get_default_verify_paths().cafile
    if not f or not os.path.isfile(f):
        raise RuntimeError(f"no certificate bundle: {f or 'none set'}")
    ssl.create_default_context().load_verify_locations(f)
    return f


def dsd_neo():
    import dsd_neo as d
    with tempfile.TemporaryDirectory(prefix="sdrscannerpy-self-test-") as tmp:
        wrapper = d.install(folder=os.path.join(tmp, "dsd-neo"), out=lambda *a: None)
        r = subprocess.run([wrapper, "-h"], capture_output=True, text=True, timeout=30)
        if "Usage: dsd-neo" not in r.stdout + r.stderr:
            raise RuntimeError(f"exit {r.returncode}: {(r.stdout + r.stderr)[-300:]}")
    return f"{d.VERSION}, downloaded and checksummed"


def page():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, os.path.join(APP, "scanner_server.py"), "--source", "sim",
                          "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    try:
        end = time.monotonic() + 60
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                    if b"<title>sdrscannerpy" not in r.read(4096).lower():
                        raise RuntimeError("the page served is not the scanner's")
                    return f"served on port {port}"
            except OSError:
                if p.poll() is not None or time.monotonic() > end:
                    raise RuntimeError("the server did not start: " + (p.stdout.read() if p.poll()
                                                                       is not None else "60 s"))
                time.sleep(0.3)
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


for name, fn in (("Python packages", packages), ("SoapySDR", soapy), ("YAMNet", yamnet),
                 ("certificates", certificates), ("dsd-neo", dsd_neo),
                 ("scanner page (simulator)", page)):
    check(name, fn)
print("self-test " + ("FAILED: " + ", ".join(failed) if failed else "passed"))
sys.exit(1 if failed else 0)
