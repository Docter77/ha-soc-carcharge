"""Deterministic private preview archives; no upload, deployment or device access."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "carcharge_observer"
ASSETS = (
    'carcharge-debug-card-v34.js',
    'carcharge-live-ui-v21.mjs',
    'carcharge-debug-card-v33.js',
    'carcharge-live-ui-v20.mjs',
    'carcharge-live-model-v12.mjs',
    'carcharge-debug-card-v32.js',
    'carcharge-live-ui-v19.mjs',
    'carcharge-debug-card-v31.js',
    'carcharge-live-ui-v18.mjs',
    'carcharge-live-model-v11.mjs',
    'carcharge-debug-card-v30.js',
    'carcharge-live-ui-v17.mjs',
    'carcharge-live-model-v10.mjs',
    'carcharge-debug-card-v29.js',
    'carcharge-live-ui-v16.mjs',
    'carcharge-live-model-v9.mjs',
    'carcharge-debug-card-v28.js',
    'carcharge-live-ui-v15.mjs',
    'carcharge-live-model-v8.mjs',
    'carcharge-debug-card-v13.js',
    'carcharge-live-model-v1.mjs',
    'carcharge-live-ui-v1.mjs',
    'carcharge-visuals-v1.mjs',
    'carcharge-pvflow-view-v2.mjs',
    'carcharge-control-ui-v2.mjs',
    'carcharge-control-model-v1.mjs',
    'carcharge-pvflow-view-v1.mjs',
    'carcharge-pvflow-battery-v1.mjs',
    'carcharge-simulator-v6.mjs',
    'carcharge-simulator-v7.mjs',
    'carcharge-target-v3.mjs',
    'carcharge-storage-plant-v1.mjs',
    'carcharge-simulator-ui-v5.mjs',
    'carcharge-simulator-ui-v6.mjs',
    'carcharge-simulator-v5.mjs',
    'carcharge-target-v2.mjs',
    'carcharge-phase-v1.mjs',
    'carcharge-debug-card-v20.js',
    'carcharge-heating-artwork-v1.mjs',
    'carcharge-live-model-v2.mjs',
    'carcharge-live-model-v3.mjs',
    'carcharge-live-model-v5.mjs',
    'carcharge-live-ui-v2.mjs',
    'carcharge-live-ui-v8.mjs',
    'carcharge-mercedes-artwork-v2.mjs',
    'carcharge-preview-preferences-v1.mjs',
    'carcharge-pvflow-view-v4.mjs',
    'carcharge-quiet-takeover-v1.mjs',
    'mercedes-standard.svg',
    'carcharge-debug-card-v21.js',
    'carcharge-display-cache-v1.mjs',
    'carcharge-live-ui-v9.mjs',
    'carcharge-display-power-v1.mjs',
    'carcharge-live-ui-v10.mjs',
    'carcharge-debug-card-v22.js',
    'carcharge-debug-card-v23.js',
    'carcharge-debug-card-v24.js',
    'carcharge-live-ui-v11.mjs',
    'carcharge-debug-card-v25.js',
    'carcharge-live-ui-v12.mjs',
    'carcharge-live-model-v6.mjs',
    'carcharge-debug-card-v26.js',
    'carcharge-live-ui-v13.mjs',
    'carcharge-debug-card-v27.js',
    'carcharge-live-ui-v14.mjs',
    'carcharge-pvflow-view-v5.mjs',
    'carcharge-live-model-v7.mjs',
)

DOCS = ("INSTALL.md", "INSTALL_DE.md", "INPUTS.md", "BEHAVIOR.md", "RELEASE.md", "SETUP_TARGET.md", "PVFLOW_ARTWORK.md", "ARTWORK.md", "VEHICLE_IDENTITY.md")
FORBIDDEN = (
    re.compile(r"\b192\.168\.\d+\.\d+\b"),
    re.compile(r"\b(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b"),
    re.compile(r"(?i)bearer\s+[a-z0-9._-]{20,}"),
    re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
    re.compile(r"(?i)[a-z]:[/\\]users[/\\][^/\\\s]+"),
)


def screen(files):
    for name, content in files.items():
        if ".." in Path(name).parts or name.startswith(("/", "\\")):
            raise ValueError("unsafe_archive_path")
        if name.endswith(".png"):
            if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("invalid_brand_image:" + name)
            continue
        text = content.decode("utf-8")
        if any(pattern.search(text) for pattern in FORBIDDEN):
            raise ValueError("private_content_in:" + name)


def write_zip(path, files):
    screen(files)
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
        for name, content in sorted(files.items()):
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, content)
    with ZipFile(path) as z:
        if z.testzip() is not None or set(z.namelist()) != set(files):
            raise ValueError("archive_verification_failed")
    return {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "files": len(files),
    }


def build(output, root=ROOT, require_publish_ready=False):
    component = root / "custom_components" / DOMAIN
    manifest = json.loads((component / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:b\d+)?", version):
        raise ValueError("invalid_version")
    blockers = []
    hacs = json.loads((root / "hacs.json").read_text(encoding="utf-8"))
    if not hacs.get("name") or not hacs.get("homeassistant"):
        raise ValueError("hacs_metadata_incomplete")
    if len([p for p in (root / "custom_components").iterdir() if p.is_dir() and p.name != "__pycache__"]) != 1:
        raise ValueError("hacs_requires_one_integration")
    if not (root / "LICENSE").is_file():
        blockers.append("license_missing")
    for field in ("documentation", "issue_tracker", "codeowners"):
        if not manifest.get(field):
            blockers.append("manifest_" + field + "_missing")
    if require_publish_ready and blockers:
        raise ValueError("publication_blocked:" + ",".join(blockers))
    # Fail on unsynchronized canonical/bundled core rather than silently rebuilding it.
    canonical = {p.name: p.read_bytes() for p in (root / "carcharge_core").glob("*.py")}
    bundled = {p.name: p.read_bytes() for p in (component / "core").glob("*.py")}
    if canonical != bundled:
        raise ValueError("core_bundle_out_of_sync")
    backend = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in component.rglob("*")
        if p.is_file() and p.suffix in (".py", ".json", ".js", ".mjs", ".png", ".svg") and "__pycache__" not in p.parts
    }
    for name in ASSETS:
        if (root / "frontend" / name).read_bytes() != (component / "frontend" / name).read_bytes():
            raise ValueError("frontend_bundle_out_of_sync:" + name)
    assets = {"www/carcharge/" + name: (root / "frontend" / name).read_bytes() for name in ASSETS}
    for name, data in assets.items():
        for imp in re.findall(r"(?:from\s*|import\s*)['\"]\./([^'\"]+)['\"]", data.decode()):
            if "www/carcharge/" + imp not in assets:
                raise ValueError("frontend_dependency_missing:" + name + ":" + imp)
    docs = {"README.md": (root / "README.md").read_bytes()}
    docs.update({"docs/" + name: (root / "docs" / name).read_bytes() for name in DOCS})
    for name in ("LICENSE", "CHANGELOG.md"):
        if (root / name).exists():
            docs[name] = (root / name).read_bytes()
    blueprint = "blueprints/automation/scc/goe_unplug_lock.yaml"
    docs[blueprint] = (root / blueprint).read_bytes()
    install = backend | assets | docs
    source = dict(backend) | docs
    for folder in ("carcharge_core", "frontend", "tests", "tools", ".github"):
        for p in (root / folder).rglob("*"):
            if p.is_file() and p.suffix in (".py", ".js", ".mjs", ".yml", ".yaml", ".svg"):
                source[p.relative_to(root).as_posix()] = p.read_bytes()
    source["pyproject.toml"] = (root / "pyproject.toml").read_bytes()
    source["hacs.json"] = (root / "hacs.json").read_bytes()
    source[".gitignore"] = (root / ".gitignore").read_bytes()
    source["index.html"] = (root / "index.html").read_bytes()
    screen(source)
    output.mkdir(parents=True, exist_ok=True)
    result = {
        "version": version,
        "published": False,
        "publication_blockers": blockers,
        "artifacts": [
            write_zip(output / f"scc-{version}-install.zip", install),
            write_zip(output / f"scc-{version}-source.zip", source),
        ],
    }
    (output / "build.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-publish-ready", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.output, require_publish_ready=args.require_publish_ready), indent=2))
