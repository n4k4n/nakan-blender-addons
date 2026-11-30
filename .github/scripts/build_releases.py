"""Build a download for every add-on whose current version has no GitHub Release yet.

Writes dist/<tag>/ with the file(s) and prints one line per add-on to release:
<tag>\t<title>
"""
import ast
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
ADDONS = ROOT / "addons"
DIST = ROOT / "dist"


def bl_info_version(py):
    tree = ast.parse(py.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "bl_info":
            info = ast.literal_eval(node.value)
            return ".".join(str(x) for x in info["version"])
    return None


def manifest_version(toml):
    m = re.search(r'^version\s*=\s*"([^"]+)"', toml.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def zip_dir(src, dest, with_folder):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob("*")):
            if f.is_dir() or "__pycache__" in f.parts:
                continue
            arc = f.relative_to(src.parent if with_folder else src)
            z.write(f, arc.as_posix())


def manifest_wheels(toml):
    """Wheel paths listed in the manifest's top-level `wheels = [...]`."""
    m = re.search(r'^wheels\s*=\s*\[(.*?)\]', toml.read_text(encoding="utf-8"), re.M | re.S)
    return re.findall(r'"([^"]+\.whl)"', m.group(1)) if m else []


def manifest_platforms(toml):
    m = re.search(r'^platforms\s*=\s*\[(.*?)\]', toml.read_text(encoding="utf-8"), re.M | re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def manifest_id(toml):
    m = re.search(r'^id\s*=\s*"([^"]+)"', toml.read_text(encoding="utf-8"), re.M)
    return m.group(1)


def wheel_platform(filename):
    """Blender platform name a wheel is for, or None for pure-Python wheels."""
    tag = filename[:-4].split("-")[-1]
    if tag == "any":
        return None
    if tag.startswith("win_amd64"):
        return "windows-x64"
    if tag.startswith("win_arm64"):
        return "windows-arm64"
    if "macosx" in tag:
        return "macos-arm64" if "arm64" in tag else "macos-x64"
    if "linux" in tag:
        return "linux-arm64" if "aarch64" in tag else "linux-x64"
    return None


def fetch_wheel(filename, dest):
    """Download a wheel from PyPI by its exact file name (wheels are not kept in the repo)."""
    import json
    import urllib.request
    name, version = filename.split("-")[:2]
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json") as r:
        files = json.load(r)["urls"]
    url = next(f["url"] for f in files if f["filename"] == filename)
    with urllib.request.urlopen(url) as r, open(dest, "wb") as out:
        shutil.copyfileobj(r, out)


def build_split_extension(pkg, manifest, version, out):
    """Like `blender --command extension build --split-platforms`: one zip per platform,
    each with only that platform's wheels and a generated section in the manifest."""
    wheels = manifest_wheels(manifest)
    cache = DIST / "_wheels"
    cache.mkdir(parents=True, exist_ok=True)
    for w in wheels:
        name = pathlib.PurePosixPath(w).name
        local = pkg / w
        if local.exists():
            shutil.copy2(local, cache / name)
        elif not (cache / name).exists():
            fetch_wheel(name, cache / name)
    ext_id = manifest_id(manifest)
    base = manifest.read_text(encoding="utf-8").split("\n# BEGIN GENERATED CONTENT.")[0].rstrip() + "\n"
    for platform in manifest_platforms(manifest):
        mine = [w for w in wheels if wheel_platform(pathlib.PurePosixPath(w).name) in (None, platform)]
        generated = (
            "\n\n# BEGIN GENERATED CONTENT.\n# This must not be included in source manifests.\n"
            "[build.generated]\n"
            f'platforms = ["{platform}"]\n'
            "wheels = [" + ", ".join(f'"{w}"' for w in mine) + "]\n"
            "# END GENERATED CONTENT.\n"
        )
        dest = out / f"{ext_id}-{version.replace('.', '_')}-{platform.replace('-', '_')}.zip"
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(pkg.rglob("*")):
                rel = f.relative_to(pkg)
                if f.is_dir() or "__pycache__" in f.parts or rel.parts[0] in ("wheels", "tests"):
                    continue
                if rel.as_posix() == "blender_manifest.toml":
                    z.writestr(rel.as_posix(), base + generated)
                else:
                    z.write(f, rel.as_posix())
            for w in mine:
                z.write(cache / pathlib.PurePosixPath(w).name, w.lstrip("./"))


def existing_tags():
    out = subprocess.run(["gh", "release", "list", "--limit", "500", "--json", "tagName",
                          "--jq", ".[].tagName"], capture_output=True, text=True, check=True)
    return set(out.stdout.split())


def main():
    have = existing_tags()
    for folder in sorted(p for p in ADDONS.iterdir() if p.is_dir()):
        pkgs = [d for d in folder.iterdir() if d.is_dir() and (d / "__init__.py").exists()]
        files = []
        if pkgs:
            pkg = pkgs[0]
            manifest = pkg / "blender_manifest.toml"
            version = manifest_version(manifest) if manifest.exists() else bl_info_version(pkg / "__init__.py")
        else:
            files = sorted(folder.glob("*.py"))
            version = bl_info_version(files[0]) if files else None
        if not version:
            print(f"skip {folder.name}: no version found", file=sys.stderr)
            continue
        tag = f"{folder.name}-v{version}"
        if tag in have:
            continue
        out = DIST / tag
        out.mkdir(parents=True, exist_ok=True)
        if pkgs and manifest.exists() and manifest_wheels(manifest):
            # extensions with compiled wheels: one zip per platform
            build_split_extension(pkg, manifest, version, out)
        elif pkgs:
            # extensions keep the manifest at the root of the zip
            zip_dir(pkg, out / f"{pkg.name}_{version}.zip", with_folder=not manifest.exists())
        else:
            for f in files:
                shutil.copy2(f, out / f.name)
        title = (folder / "README.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
        print(f"{tag}\t{title} {version}")


if __name__ == "__main__":
    main()
