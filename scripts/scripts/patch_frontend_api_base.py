from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

OLD_VALUES = [
    '"http://localhost:5000/api"',
    "'http://localhost:5000/api'",
    "`http://localhost:5000/api`",
]

changed_files = []

for path in SRC.rglob("*"):
    if path.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
        continue

    text = path.read_text(encoding="utf-8")
    new_text = text

    for old in OLD_VALUES:
        new_text = new_text.replace(old, '"/api"')

    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
        changed_files.append(str(path.relative_to(ROOT)))

print("Frontend API patch complete.")
if changed_files:
    print("Updated files:")
    for item in changed_files:
        print(" -", item)
else:
    print("No hardcoded localhost API strings found.")
