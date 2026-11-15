from pathlib import Path
import re

PROJECT_ROOT = Path.cwd()

FILES = [
    PROJECT_ROOT / "backend" / "routes" / "dashboard.py",
    PROJECT_ROOT / "backend" / "routes" / "intelligence.py",
]

def add_json_safe_function(text: str) -> str:
    if "def json_safe(" in text:
        return text

    helper = r'''

def json_safe(value):
    """Convert Path objects and nested structures into JSON-safe values."""
    from pathlib import Path as _Path

    if isinstance(value, _Path):
        return str(value)

    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}

    if isinstance(value, list):
        return [json_safe(v) for v in value]

    if isinstance(value, tuple):
        return [json_safe(v) for v in value]

    if isinstance(value, set):
        return [json_safe(v) for v in value]

    return value
'''

    # Insert helper after imports.
    lines = text.splitlines()
    insert_at = 0

    while insert_at < len(lines) and (
        lines[insert_at].startswith("import ")
        or lines[insert_at].startswith("from ")
        or lines[insert_at].strip() == ""
    ):
        insert_at += 1

    lines.insert(insert_at, helper)
    return "\n".join(lines) + "\n"


def patch_jsonify_calls(text: str) -> str:
    # Most important simple cases.
    text = text.replace("return jsonify(payload), status", "return jsonify(json_safe(payload)), status")
    text = text.replace("return jsonify(payload)", "return jsonify(json_safe(payload))")

    # Patch direct jsonify({...}) blocks safely by wrapping the dict.
    text = text.replace("return jsonify({", "return jsonify(json_safe({")

    # When we wrap jsonify({ ... }) we need to close json_safe before jsonify.
    # This handles common Flask return styles.
    text = text.replace("}), status", "})), status")
    text = text.replace("})\n", "}))\n")

    # Avoid double-wrapping if script is run twice.
    text = text.replace("jsonify(json_safe(json_safe(", "jsonify(json_safe(")
    text = text.replace("json_safe(json_safe(payload))", "json_safe(payload)")

    return text


for file_path in FILES:
    text = file_path.read_text(encoding="utf-8")
    original = text

    text = add_json_safe_function(text)
    text = patch_jsonify_calls(text)

    if text != original:
        file_path.write_text(text, encoding="utf-8")
        print(f"UPDATED: {file_path}")
    else:
        print(f"NO CHANGE: {file_path}")

print("Done.")