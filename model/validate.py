# SPDX-License-Identifier: Apache-2.0
"""Offline reference validator for the 0.2.0 exchange schema and its graph rules."""
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).parent
CATALOG = json.loads((BASE / "catalog.json").read_text())
SCHEMA = json.loads((BASE / "exchange.schema.json").read_text())


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def shape(value, spec, path):
    if "$ref" in spec:
        return shape(value, SCHEMA["$defs"][spec["$ref"].split("/")[-1]], path)
    if "enum" in spec:
        if value not in spec["enum"]:
            raise ValueError(f"{path} requires version {' or '.join(spec['enum'])}")
        return
    actual = {str:"string", bool:"boolean", int:"integer", dict:"object", list:"array"}.get(type(value))
    wanted = spec["type"]
    if actual not in (wanted if isinstance(wanted, list) else [wanted]):
        raise ValueError(f"{path} has the wrong type")
    if actual == "object":
        if len(value) > spec.get("maxProperties", len(value)):
            raise ValueError(f"{path} has too many attributes")
        for key in spec.get("required", []):
            if key not in value:
                raise ValueError(f"{path} needs {key}")
        for key, child in value.items():
            if "propertyNames" in spec:
                shape(key, spec["propertyNames"], path + ".field")
            rule = spec.get("properties", {}).get(key, spec["additionalProperties"])
            if not rule:
                raise ValueError(f"{path} contains an unsupported field")
            shape(child, rule, path + "." + (key if "properties" in spec else "attribute"))
    elif actual == "array":
        for i, child in enumerate(value):
            shape(child, spec["items"], f"{path}[{i}]")
    elif actual == "string":
        if not spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", len(value)) or not re.search(spec.get("pattern",""),value):
            raise ValueError(f"{path} is blank or outside the allowed length")


def validate(data):
    shape(data, SCHEMA, "exchange")
    groups = {}
    for kind in ("classes", "locations", "items"):
        rows = data[kind]
        groups[kind] = index = {x["id"]: x for x in rows}
        if len(index) != len(rows):
            raise ValueError(f"Duplicate identifier in {kind}")
        if kind == "items":
            continue
        if kind == "classes":
            if any(not k.startswith("x-") for k in index):
                raise ValueError("Extension classes need an x- prefix")
            index.update(CATALOG["classes"])
        done = set()
        for key in index:
            seen = set()
            while key and key not in done:
                if key not in index or key in seen:
                    raise ValueError(f"Missing parent or cycle in {kind}")
                seen.add(key)
                key = index[key].get("parent")
            done.update(seen)
    for i, row in enumerate(data["items"]):
        if row["class"] not in groups["classes"]:
            raise ValueError(f"Unknown class on item {i}")
        if "location" in row and row["location"] not in groups["locations"]:
            raise ValueError(f"Unknown location on item {i}")
        for key, value in list(row["attributes"].items()) + [(f["field"], f["value"]) for f in row.get("evidence", [])]:
            # An attribute added later was free text in files of an earlier version.
            if key in CATALOG["attributes"] and data["version"] >= CATALOG["attributes"][key].get("since", ""):
                shape(value, CATALOG["attributes"][key], f"items[{i}].{key}")
    edges = set()
    for i, edge in enumerate(data["relationships"]):
        a, t, b = edge["from"], edge["type"], edge["to"]
        if a == b or a not in groups["items"] or b not in groups["items"] or t not in CATALOG["relationships"]:
            raise ValueError(f"Unknown type, self-link or missing endpoint on relationship {i}")
        if (a,t,b) in edges:
            raise ValueError(f"Duplicate relationship {i}")
        edges.add((a,t,b))


if __name__ == "__main__":
    try:
        validate(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"), object_pairs_hook=unique))
    except (ValueError, OSError, IndexError, RecursionError) as error:
        sys.exit(f"Invalid exchange: {error}")
    print("Valid service knowledge exchange " + CATALOG["version"])
