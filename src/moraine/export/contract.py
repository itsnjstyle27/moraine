"""Write the JSON Schema of the web data contract (input to ``npm run gen:types``)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic.json_schema import models_json_schema

from moraine.export.schema import EXPORTED_MODELS


def _clean(node: Any, *, is_model: bool = False) -> Any:
    """Make pydantic's schema friendly to json-schema-to-typescript.

    * Property titles become one type alias per field in the generated code; drop them (model
      titles stay, they name the interfaces).
    * Tuples use draft 2020-12 ``prefixItems``, which the generator types as ``unknown``;
      rewrite them in the draft-07 array form it understands.
    """
    if isinstance(node, list):
        return [_clean(item) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "title" and not is_model:
            continue
        if key == "$defs":
            out[key] = {name: _clean(model, is_model=True) for name, model in value.items()}
        elif key == "properties":
            out[key] = {name: _clean(prop) for name, prop in value.items()}
        else:
            out[key] = _clean(value)
    if "prefixItems" in out:
        out["items"] = out.pop("prefixItems")
        out["additionalItems"] = False
    return out


def json_schema() -> dict[str, Any]:
    _, schema = models_json_schema(
        [(model, "serialization") for model in EXPORTED_MODELS.values()], title="MoraineData"
    )
    schema = _clean(schema, is_model=True)
    # A root object referencing every exported model, so the generator emits all of them.
    schema["type"] = "object"
    schema["properties"] = {name: {"$ref": f"#/$defs/{name}"} for name in EXPORTED_MODELS}
    schema["additionalProperties"] = False
    return schema


def write_schema(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_schema(), indent=2) + "\n", encoding="utf-8")
    return path
