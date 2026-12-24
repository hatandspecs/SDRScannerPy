"""Heard's right-click on a recording: show it in its folder, copy its path.
The desktop's tools are stood in for, so no file manager opens."""
import asyncio
import subprocess

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

import scanner_server as srv


class Stub:
    def __init__(self, path):
        self.path = path

    def recording_file(self, hid, n):
        return self.path if (hid, n) == ("a1", 0) else None


def request(method, url, path, origin=None):
    app = web.Application()
    app["scanner"] = Stub(path)
    hid, n = url.rsplit("/", 2)[-2:]
    headers = {"Host": "127.0.0.1:8074"}
    if origin:
        headers["Origin"] = origin
    return make_mocked_request(method, url, headers=headers, app=app,
                               match_info={"id": hid, "n": n})


def test_the_file_manager_is_asked_to_select_the_file(monkeypatch, tmp_path):
    f = tmp_path / "my clips" / "146.5200 call.wav"
    calls = []

    def run(args, **kw):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)
    monkeypatch.setattr(srv.subprocess, "run", run)
    assert srv.show_in_folder(str(f)) == "selected"
    assert calls[0][-2] == "array:string:file://" + str(f).replace(" ", "%20")


def test_without_a_file_manager_service_the_folder_opens(monkeypatch, tmp_path):
    f = tmp_path / "x.wav"
    opened = []
    monkeypatch.setattr(srv.subprocess, "run",
                        lambda args, **kw: subprocess.CompletedProcess(args, 1))
    monkeypatch.setattr(srv.subprocess, "Popen", lambda args, **kw: opened.append(args))
    assert srv.show_in_folder(str(f)) == "folder"
    assert opened == [["xdg-open", str(tmp_path)]]


def test_the_appimage_libraries_are_not_passed_to_desktop_tools(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_x")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_x/usr/lib")
    assert "LD_LIBRARY_PATH" not in srv.host_env()
    monkeypatch.delenv("APPDIR")
    assert "LD_LIBRARY_PATH" in srv.host_env()


def test_only_files_heard_names_and_only_from_this_page(monkeypatch, tmp_path):
    f = str(tmp_path / "x.wav")
    monkeypatch.setattr(srv, "show_in_folder", lambda p: "selected")
    r = asyncio.run(srv.recording_path(request("GET", "/recpath/a1/0", f)))
    assert r.status == 200 and b'"path"' in r.body
    with pytest.raises(web.HTTPNotFound) as gone:
        asyncio.run(srv.recording_path(request("GET", "/recpath/zz/0", f)))
    assert gone.value.content_type == "application/json"      # not the plain route-missing 404
    with pytest.raises(web.HTTPForbidden):
        asyncio.run(srv.reveal(request("POST", "/reveal/a1/0", f, origin="https://example.com")))
    r = asyncio.run(srv.reveal(request("POST", "/reveal/a1/0", f, origin="http://127.0.0.1:8074")))
    assert r.status == 200 and b'"selected"' in r.body
