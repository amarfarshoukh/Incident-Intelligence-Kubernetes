"""
Discover runtime files/folders used by the CNRS-L OIP application before Dockerizing.

Run from the project root, for example:
    cd "C:\\Users\\user\\OneDrive - Lebanese University\\Documents\\GitHub\\Incident_Project\\Website_Design_Final_FYP"
    python scripts\\discover_runtime_paths.py

Outputs:
    docker_path_report.txt
    docker_path_report.json
    copy_runtime_artifacts.ps1
"""

from __future__ import annotations

import ast
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path.cwd().resolve()
BACKEND_DIR = ROOT / "backend"
DATA_DIR = BACKEND_DIR / "data"

SKIP_DIRS = {
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "dist",
    "build",
    ".next",
    "coverage",
}

SCAN_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".json",
    ".env",
    ".txt",
    ".md",
    ".yml",
    ".yaml",
    ".conf",
}

RUNTIME_EXTENSIONS = {
    ".json",
    ".geojson",
    ".pkl",
    ".pickle",
    ".joblib",
    ".npy",
    ".npz",
    ".csv",
    ".txt",
    ".pt",
    ".pth",
    ".bin",
    ".safetensors",
    ".model",
    ".onnx",
    ".faiss",
    ".parquet",
    ".sqlite",
    ".db",
}

LOAD_PATTERNS = [
    "open(",
    "json.load",
    "pickle.load",
    "joblib.load",
    "np.load",
    "numpy.load",
    "pd.read_",
    "pandas.read_",
    "read_csv",
    "read_json",
    "read_parquet",
    "SentenceTransformer",
    "from_pretrained",
    "load_model",
    "torch.load",
]

WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:\\\\[^\"'\n\r<>|]+")
UNIX_PATH_RE = re.compile(r"(?<![\w])/(?:app|mnt|home|data|models|root|var|opt)/[^\"'\n\r]+")
ENV_RE = re.compile(r"(?:os\.getenv|os\.environ\.get)\(\s*[\"']([A-Z0-9_]+)[\"']")


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIRS for part in path.parts)


def iter_files(root: Path):
    for path in root.rglob("*"):
        if should_skip(path):
            continue
        if path.is_file() and (path.suffix.lower() in SCAN_EXTENSIONS or path.name == ".env"):
            yield path


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def clean_found_path(value: str) -> str:
    value = str(value).strip()
    value = value.replace("\\\\", "\\")
    value = value.rstrip(" ,);]}\"")
    return value


def looks_like_runtime_path(value: str) -> bool:
    v = value.strip()
    lower = v.lower()

    if WINDOWS_PATH_RE.search(v) or UNIX_PATH_RE.search(v):
        return True

    if "fyp-operational-intelligence" in lower:
        return True

    if "incident_project" in lower or "website_design_final_fyp" in lower:
        return True

    if any(lower.endswith(ext) for ext in RUNTIME_EXTENSIONS):
        return True

    if any(token in lower for token in ["layer8", "layer11", "layer12", "geojson", "keyword", "model", "embedding"]):
        if any(ext in lower for ext in RUNTIME_EXTENSIONS) or "/" in v or "\\" in v:
            return True

    return False


def ast_string_constants(path: Path, text: str):
    if path.suffix.lower() != ".py":
        return []
    try:
        tree = ast.parse(text)
    except Exception:
        return []
    values = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if looks_like_runtime_path(node.value):
                values.append((node.value, getattr(node, "lineno", None)))
    return values


def line_number_for_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def resolve_candidate(candidate: str) -> dict[str, Any]:
    original = candidate
    candidate = clean_found_path(candidate)

    # Keep unresolved strings, but try filesystem checks for absolute paths.
    exists = False
    is_dir = False
    is_file = False
    size_bytes = None
    resolved = candidate

    try:
        p = Path(candidate)
        if p.exists():
            exists = True
            is_dir = p.is_dir()
            is_file = p.is_file()
            resolved = str(p.resolve())
            if is_file:
                try:
                    size_bytes = p.stat().st_size
                except Exception:
                    size_bytes = None
    except Exception:
        pass

    return {
        "original": original,
        "path": candidate,
        "exists_on_this_laptop": exists,
        "is_dir": is_dir,
        "is_file": is_file,
        "size_bytes": size_bytes,
        "resolved": resolved,
    }


def suggest_destination(src_path: str) -> str:
    # Preserve recognizable project subtrees inside backend/data.
    normalized = src_path.replace("\\", "/")
    lower = normalized.lower()

    markers = [
        "FYP-Operational-Intelligence/",
        "Incident_Project/",
        "Website_Design_Final_FYP/",
    ]

    for marker in markers:
        idx = lower.find(marker.lower())
        if idx != -1:
            relative = normalized[idx:].strip("/")
            return str((DATA_DIR / "external" / Path(relative)).as_posix()).replace("/", os.sep)

    # If no marker exists, put it under external with the filename/folder name.
    name = Path(src_path).name or "runtime_artifact"
    return str((DATA_DIR / "external" / name).as_posix()).replace("/", os.sep)


def ps_quote(path: str) -> str:
    return "'" + path.replace("'", "''") + "'"


def main():
    findings = []
    env_vars = defaultdict(list)
    files_scanned = 0

    for file_path in iter_files(ROOT):
        files_scanned += 1
        rel_file = str(file_path.relative_to(ROOT))
        text = read_text(file_path)
        if not text:
            continue

        for env_match in ENV_RE.finditer(text):
            env_vars[env_match.group(1)].append({
                "file": rel_file,
                "line": line_number_for_offset(text, env_match.start()),
            })

        # Raw Windows/Unix absolute paths.
        for regex in [WINDOWS_PATH_RE, UNIX_PATH_RE]:
            for match in regex.finditer(text):
                value = clean_found_path(match.group(0))
                if not looks_like_runtime_path(value):
                    continue
                line = line_number_for_offset(text, match.start())
                resolved = resolve_candidate(value)
                findings.append({
                    "file": rel_file,
                    "line": line,
                    "kind": "absolute_path",
                    **resolved,
                    "suggested_destination": suggest_destination(resolved["path"]),
                })

        # Python string constants that look like runtime resources.
        for value, line in ast_string_constants(file_path, text):
            value = clean_found_path(value)
            resolved = resolve_candidate(value)
            findings.append({
                "file": rel_file,
                "line": line,
                "kind": "python_string_constant",
                **resolved,
                "suggested_destination": suggest_destination(resolved["path"]),
            })

        # Relative paths near known loading operations.
        lines = text.splitlines()
        for i, line_text in enumerate(lines, start=1):
            if not any(p in line_text for p in LOAD_PATTERNS):
                continue
            quoted_strings = re.findall(r"[\"']([^\"']+)[\"']", line_text)
            for value in quoted_strings:
                if looks_like_runtime_path(value):
                    resolved = resolve_candidate(value)
                    findings.append({
                        "file": rel_file,
                        "line": i,
                        "kind": "loader_line_string",
                        **resolved,
                        "suggested_destination": suggest_destination(resolved["path"]),
                    })

    # Deduplicate by file, line, path.
    unique = []
    seen = set()
    for item in findings:
        key = (item["file"], item.get("line"), item["path"])
        if key not in seen:
            seen.add(key)
            unique.append(item)

    by_path = {}
    for item in unique:
        by_path.setdefault(item["path"], []).append({
            "file": item["file"],
            "line": item.get("line"),
            "kind": item["kind"],
        })

    unique_paths = []
    for path_value, refs in sorted(by_path.items()):
        resolved = resolve_candidate(path_value)
        unique_paths.append({
            **resolved,
            "references": refs,
            "suggested_destination": suggest_destination(path_value),
        })

    report = {
        "project_root": str(ROOT),
        "backend_dir": str(BACKEND_DIR),
        "recommended_runtime_data_dir": str(DATA_DIR),
        "files_scanned": files_scanned,
        "environment_variables_found": dict(env_vars),
        "unique_runtime_paths": unique_paths,
        "all_references": unique,
    }

    json_path = ROOT / "docker_path_report.json"
    txt_path = ROOT / "docker_path_report.txt"
    ps1_path = ROOT / "copy_runtime_artifacts.ps1"

    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = []
    lines.append("CNRS-L OIP Docker Runtime Path Discovery")
    lines.append("=" * 55)
    lines.append(f"Project root: {ROOT}")
    lines.append(f"Files scanned: {files_scanned}")
    lines.append(f"Recommended runtime data folder: {DATA_DIR}")
    lines.append("")

    lines.append("ENVIRONMENT VARIABLES FOUND")
    lines.append("-" * 55)
    if env_vars:
        for env, refs in sorted(env_vars.items()):
            refs_txt = ", ".join(f"{r['file']}:{r['line']}" for r in refs[:6])
            lines.append(f"{env}: {refs_txt}")
    else:
        lines.append("No os.getenv/os.environ.get variables found.")
    lines.append("")

    lines.append("UNIQUE RUNTIME PATHS / FILES / FOLDERS")
    lines.append("-" * 55)
    if not unique_paths:
        lines.append("No obvious runtime paths found.")
    for idx, item in enumerate(unique_paths, start=1):
        lines.append(f"[{idx}] {item['path']}")
        lines.append(f"    Exists on laptop: {item['exists_on_this_laptop']} | file: {item['is_file']} | dir: {item['is_dir']}")
        lines.append(f"    Suggested copy destination: {item['suggested_destination']}")
        for ref in item["references"][:8]:
            lines.append(f"    Used in: {ref['file']}:{ref['line']} ({ref['kind']})")
        if len(item["references"]) > 8:
            lines.append(f"    ... plus {len(item['references']) - 8} more references")
        lines.append("")

    lines.append("COPY PLAN")
    lines.append("-" * 55)
    lines.append("A PowerShell copy helper was generated: copy_runtime_artifacts.ps1")
    lines.append("Review it before running because it copies runtime files/folders into backend/data/external.")

    txt_path.write_text("\n".join(lines), encoding="utf-8")

    ps_lines = []
    ps_lines.append("# Auto-generated copy plan for CNRS-L OIP Docker runtime artifacts")
    ps_lines.append("# Review before running.")
    ps_lines.append("$ErrorActionPreference = 'Stop'")
    ps_lines.append("")
    copied = set()
    for item in unique_paths:
        src = item["path"]
        if src in copied:
            continue
        copied.add(src)
        if not item["exists_on_this_laptop"]:
            ps_lines.append(f"# Missing on this laptop, cannot copy automatically: {src}")
            continue
        dst = item["suggested_destination"]
        ps_lines.append(f"Write-Host 'Copying: {src}'")
        ps_lines.append(f"New-Item -ItemType Directory -Force -Path (Split-Path {ps_quote(dst)} -Parent) | Out-Null")
        if item["is_dir"]:
            ps_lines.append(f"Copy-Item -Path {ps_quote(src)} -Destination {ps_quote(dst)} -Recurse -Force")
        else:
            ps_lines.append(f"Copy-Item -Path {ps_quote(src)} -Destination {ps_quote(dst)} -Force")
        ps_lines.append("")

    ps1_path.write_text("\n".join(ps_lines), encoding="utf-8")

    print("DONE")
    print(f"Created: {txt_path}")
    print(f"Created: {json_path}")
    print(f"Created: {ps1_path}")
    print("")
    print("Open docker_path_report.txt and send it to ChatGPT.")
    print("Review copy_runtime_artifacts.ps1 before running it.")


if __name__ == "__main__":
    main()
