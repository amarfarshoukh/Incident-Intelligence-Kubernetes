"""
Patch hardcoded Windows paths in the CNRS-L OIP backend so Docker can run them.
Run from Website_Design_Final_FYP root:
    python scripts/patch_docker_runtime_paths.py

The script creates .dockerpatch.bak backups before editing files.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path.cwd()
BACKEND_ROOT = PROJECT_ROOT / "backend"

if not BACKEND_ROOT.exists():
    raise SystemExit("ERROR: backend folder not found. Run this from Website_Design_Final_FYP root.")

WIN_FYP_VARIANTS = [
    r"C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\FYP-Operational-Intelligence",
    r"C:\\Users\\user\\OneDrive - Lebanese University\\Documents\\GitHub\\FYP-Operational-Intelligence",
    r"C:/Users/user/OneDrive - Lebanese University/Documents/GitHub/FYP-Operational-Intelligence",
]

WIN_INCIDENT_VARIANTS = [
    r"C:\Users\user\OneDrive - Lebanese University\Documents\GitHub\Incident_Project",
    r"C:\\Users\\user\\OneDrive - Lebanese University\\Documents\\GitHub\\Incident_Project",
    r"C:/Users/user/OneDrive - Lebanese University/Documents/GitHub/Incident_Project",
]

REPLACEMENTS = []
for item in WIN_FYP_VARIANTS:
    REPLACEMENTS.append((item, "/app/data/FYP-Operational-Intelligence"))
for item in WIN_INCIDENT_VARIANTS:
    REPLACEMENTS.append((item, "/app/data/Incident_Project"))

# Sometimes only folder names are used as strings. Keep these as-is if part of displayed prose,
# but patch obvious path-building fallback strings to Docker runtime roots.
ADDITIONAL_REPLACEMENTS = [
    ("/app/data/Incident_Project/Website_Design_Final_FYP", "/app"),
]

APP_PATH_RE = re.compile(r"(/app/data/(?:FYP-Operational-Intelligence|Incident_Project)[^\"'\n\r)]*)")

def normalize_app_paths(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        return match.group(1).replace("\\\\", "/").replace("\\", "/")
    return APP_PATH_RE.sub(repl, text)

files_to_patch = []
for folder in [BACKEND_ROOT / "routes", BACKEND_ROOT / "services", BACKEND_ROOT / "utils"]:
    if folder.exists():
        files_to_patch.extend(folder.rglob("*.py"))

# config/app can also contain runtime paths
for extra in [BACKEND_ROOT / "app.py", BACKEND_ROOT / "config.py"]:
    if extra.exists():
        files_to_patch.append(extra)

updated = []
for path in sorted(set(files_to_patch)):
    if "__pycache__" in path.parts:
        continue
    original = path.read_text(encoding="utf-8", errors="ignore")
    text = original

    for old, new in REPLACEMENTS + ADDITIONAL_REPLACEMENTS:
        text = text.replace(old, new)

    text = normalize_app_paths(text)

    if text != original:
        backup = path.with_suffix(path.suffix + ".dockerpatch.bak")
        if not backup.exists():
            backup.write_text(original, encoding="utf-8")
        path.write_text(text, encoding="utf-8")
        updated.append(path)

# Scan remaining Windows paths
remaining = []
for path in sorted(set(files_to_patch)):
    if "__pycache__" in path.parts:
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    if re.search(r"[A-Za-z]:\\", text):
        remaining.append(str(path.relative_to(PROJECT_ROOT)))

report_path = PROJECT_ROOT / "docker_runtime_patch_report.txt"
with report_path.open("w", encoding="utf-8") as f:
    f.write("CNRS-L OIP Docker Runtime Path Patch Report\n")
    f.write("=" * 55 + "\n\n")
    f.write("Updated files:\n")
    if updated:
        for p in updated:
            f.write(f"- {p.relative_to(PROJECT_ROOT)}\n")
    else:
        f.write("- No files changed.\n")

    f.write("\nRemaining files still containing Windows paths:\n")
    if remaining:
        for p in remaining:
            f.write(f"- {p}\n")
    else:
        f.write("- None.\n")

print("Docker path patch completed.")
print(f"Updated files: {len(updated)}")
print(f"Report written to: {report_path}")
if remaining:
    print("WARNING: Some Windows paths remain. Send docker_runtime_patch_report.txt to ChatGPT.")
else:
    print("No Windows paths remain in backend runtime files scanned.")
