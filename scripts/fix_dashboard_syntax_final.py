from pathlib import Path
import re

file = Path("backend/routes/dashboard.py")
text = file.read_text(encoding="utf-8")
original = text

# Fix broken Path(...) + raw string pattern
text = re.sub(
    r'Path\(os\.getenv\("RUNTIME_DATA_ROOT",\s*"/app/data"\)\)\s*\r?\n\s*r"\\FYP-Operational-Intelligence\\layer8\\geojson_knowledge_base_v2\.pkl"',
    'Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))\n'
    '    / "FYP-Operational-Intelligence"\n'
    '    / "layer8"\n'
    '    / "geojson_knowledge_base_v2.pkl"',
    text
)

text = re.sub(
    r'Path\(os\.getenv\("RUNTIME_DATA_ROOT",\s*"/app/data"\)\)\s*\r?\n\s*r"\\FYP-Operational-Intelligence\\layer8\\geojson_knowledge_base\.pkl"',
    'Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))\n'
    '    / "FYP-Operational-Intelligence"\n'
    '    / "layer8"\n'
    '    / "geojson_knowledge_base.pkl"',
    text
)

# Fix if the broken block is inside Path(...)
text = text.replace(
    'Path(\n    Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))\n    r"\\FYP-Operational-Intelligence\\layer8\\geojson_knowledge_base_v2.pkl"\n)',
    'Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data")) / "FYP-Operational-Intelligence" / "layer8" / "geojson_knowledge_base_v2.pkl"'
)

text = text.replace(
    'Path(\n    Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data"))\n    r"\\FYP-Operational-Intelligence\\layer8\\geojson_knowledge_base.pkl"\n)',
    'Path(os.getenv("RUNTIME_DATA_ROOT", "/app/data")) / "FYP-Operational-Intelligence" / "layer8" / "geojson_knowledge_base.pkl"'
)

if "os.getenv" in text and "import os" not in text[:1000]:
    text = "import os\n" + text

if "Path(" in text and "from pathlib import Path" not in text[:1000]:
    text = "from pathlib import Path\n" + text

file.write_text(text, encoding="utf-8")

print("UPDATED dashboard.py" if text != original else "No matching block changed")
