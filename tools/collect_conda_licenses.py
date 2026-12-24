#!/usr/bin/env python3
"""collect_conda_licenses.py PREFIX DEST -- copy every conda package's
license files into DEST/<package>/, for the AppImage.

conda and micromamba do not install a package's license files into the
environment: they stay in the package cache, in info/licenses/ of the
folder each package was unpacked to, which the environment's
conda-meta/<package>.json names (`extracted_package_dir`). This copies
them out and writes DEST/INDEX.txt: one line per package with its
version, its declared license and where it came from.

Three kinds of package have no info/licenses and are still accounted
for: one that installs its notices into the environment itself, under
share/licenses/ (the GCC runtime does), which the index points at; an
empty metapackage, which ships no files; and a public-domain one, which
has no notice to ship. Any other package with no license files found
fails the build, naming it, so the AppImage never ships a package
without its notices.

    collect_conda_licenses.py build/appimage/SDRScannerPy.AppDir/usr \\
        build/appimage/SDRScannerPy.AppDir/usr/share/licenses/conda
"""
import glob
import json
import os
import shutil
import sys


def package_dirs(meta):
    """Where the package's unpacked copy may be: the folder conda-meta
    names, then the same name in each package cache conda would use."""
    if meta.get("extracted_package_dir"):
        yield meta["extracted_package_dir"]
    fn = meta.get("fn", "")
    for ext in (".conda", ".tar.bz2"):
        if fn.endswith(ext):
            fn = fn[: -len(ext)]
    for root in filter(None, [os.environ.get("MAMBA_ROOT_PREFIX"), os.environ.get("CONDA_PREFIX"),
                              os.path.expanduser("~/micromamba"),
                              os.path.expanduser("~/.local/share/mamba"),
                              os.path.expanduser("~/.conda")]):
        yield os.path.join(root, "pkgs", fn)
    for d in filter(None, os.environ.get("CONDA_PKGS_DIRS", "").split(",")):
        yield os.path.join(d, fn)


PUBLIC_DOMAIN = {"blessing", "LicenseRef-Public-Domain", "Unlicense", "CC0-1.0"}


def collect(prefix, dest):
    os.makedirs(dest, exist_ok=True)
    index, missing = [], []
    for path in sorted(glob.glob(os.path.join(prefix, "conda-meta", "*.json"))):
        with open(path) as fh:
            meta = json.load(fh)
        name = meta["name"]
        src = next((os.path.join(d, "info", "licenses") for d in package_dirs(meta)
                    if os.path.isdir(os.path.join(d, "info", "licenses"))
                    and os.listdir(os.path.join(d, "info", "licenses"))), None)
        files = meta.get("files", [])
        installed = [f for f in files if f.startswith("share/licenses/")
                     and os.path.exists(os.path.join(prefix, f))]
        if src is not None:
            shutil.copytree(src, os.path.join(dest, name), dirs_exist_ok=True)
            where = f"{name}/"
        elif installed:
            where = "installed at " + ", ".join("usr/" + f for f in installed)
        elif not files:
            where = "a metapackage, no files"
        elif meta.get("license") in PUBLIC_DOMAIN:
            where = "public domain, no notice to ship"
        else:
            missing.append(f"{name} {meta.get('version', '')}")
            continue
        index.append(f"{name} {meta.get('version', '')}: {meta.get('license', 'license not declared')}"
                     f"; {where} ({meta.get('url', meta.get('channel', ''))})")
    with open(os.path.join(dest, "INDEX.txt"), "w") as fh:
        fh.write("The conda-forge packages in this AppImage's usr/, each with its license files in the\n"
                 "folder of its name beside this file. Each package's source is at its conda-forge\n"
                 "feedstock, https://github.com/conda-forge/<package>-feedstock.\n\n")
        fh.write("\n".join(index) + "\n")
    return index, missing


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    index, missing = collect(argv[1], argv[2])
    if missing:
        print("no license files found for: " + ", ".join(missing), file=sys.stderr)
        return 1
    print(f"license files of {len(index)} conda packages in {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
