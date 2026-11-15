from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

patterns = [
    "C:\\",
    "C:/",
    "OneDrive",
    "Documents\\GitHub",
    "Documents/GitHub",
]

matches = []

for path in BACKEND.rglob("*.py"):
    if "venv" in path.parts or "__pycache__" in path.parts:
        continue

    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()

    for i, line in enumerate(lines, start=1):
        if any(p in line for p in patterns):
            matches.append((path.relative_to(ROOT), i, line.strip()))

if not matches:
    print("No obvious hardcoded Windows paths found.")
else:
    print("Hardcoded Windows paths found. Move these paths to .env before full Docker delivery:")
    for rel, line_no, line in matches:
        print(f"{rel}:{line_no}: {line}")
