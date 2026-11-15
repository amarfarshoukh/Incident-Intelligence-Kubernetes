from pathlib import Path

project = Path.cwd()

files = [
    project / "backend" / "routes" / "dashboard.py",
    project / "backend" / "routes" / "intelligence.py",
]

old = r"C:\Users\user\OneDrive - Lebanese University\Documents\GitHub"
new = '/app/data'

for file in files:
    text = file.read_text(encoding="utf-8")
    original = text

    text = text.replace(f'r"{old}"', f'Path(os.getenv("RUNTIME_DATA_ROOT", "{new}"))')
    text = text.replace(f'"{old}"', f'Path(os.getenv("RUNTIME_DATA_ROOT", "{new}"))')
    text = text.replace(f"r'{old}'", f'Path(os.getenv("RUNTIME_DATA_ROOT", "{new}"))')
    text = text.replace(f"'{old}'", f'Path(os.getenv("RUNTIME_DATA_ROOT", "{new}"))')

    if "os.getenv" in text and "import os" not in text[:1000]:
        lines = text.splitlines()
        insert_at = 0
        while insert_at < len(lines) and (
            lines[insert_at].startswith("import ")
            or lines[insert_at].startswith("from ")
            or lines[insert_at].strip() == ""
        ):
            insert_at += 1
        lines.insert(insert_at, "import os")
        text = "\n".join(lines) + "\n"

    if "Path(" in text and "from pathlib import Path" not in text[:1000]:
        lines = text.splitlines()
        insert_at = 0
        while insert_at < len(lines) and (
            lines[insert_at].startswith("import ")
            or lines[insert_at].startswith("from ")
            or lines[insert_at].strip() == ""
        ):
            insert_at += 1
        lines.insert(insert_at, "from pathlib import Path")
        text = "\n".join(lines) + "\n"

    if text != original:
        file.write_text(text, encoding="utf-8")
        print(f"UPDATED: {file}")
    else:
        print(f"NO CHANGE: {file}")

print("Done.")