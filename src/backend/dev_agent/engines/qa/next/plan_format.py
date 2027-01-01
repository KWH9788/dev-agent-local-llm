"""Constrain model output per approved procedure. Persist only the existing executable rows."""

import json

from .policy import browser_action


class PlanFormatError(ValueError):
    pass


_TEXT = {"type": "string", "minLength": 1}
_CONTROLS = ("Click", "Check", "Uncheck")
_FIELDS = ("Fill", "FillExact")


def _shape(engine, fields, optional=None):
    required = {"engine": {"enum": [engine]}, **fields, "expected": _TEXT}
    return {"type": "object", "properties": {**required, **(optional or {})},
            "required": list(required), "additionalProperties": False}


def plan_schema(slots):
    browser = [
        _shape("browser", dict(op={"enum": ["Observe", "Reload"]}, condition=_TEXT)),
        _shape("browser", dict(op={"enum": list(_CONTROLS)}, label=_TEXT, condition=_TEXT)),
        _shape("browser", dict(op={"enum": ["Select"]}, label=_TEXT, value=_TEXT, condition=_TEXT)),
        _shape("browser", dict(op={"enum": list(_FIELDS)}, label=_TEXT,
                               value={"type": "string"}, condition=_TEXT)),
    ]
    api = _shape("api", dict(action=_TEXT, method={"enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                             path=_TEXT, status_code={"type": "integer", "minimum": 100, "maximum": 599}),
                 dict(json={"type": ["object", "array"]}, assertions={"type": "object"}))
    choices = {"browser": browser, "contract": browser + [_shape("api", dict(action=_TEXT))],
               "mixed": browser + [api]}
    definitions = {}
    properties = {}
    for slot, (_, _, mode, expected) in slots.items():
        key = mode if expected is None else f"{mode}_final"
        if key not in definitions:
            actions = {"type": "array", "items": {"anyOf": choices[mode]}}
            if expected is None:
                definitions[key] = dict(actions, minItems=1)
            else:
                terminal = []
                for shape in choices[mode]:
                    fields = {k: v for k, v in shape["properties"].items() if k != "expected"}
                    required = [k for k in shape["required"] if k != "expected"]
                    terminal.append(dict(shape, properties=fields, required=required))
                definitions[key] = {"type": "object", "required": ["before", "last"],
                                    "properties": {"before": actions, "last": {"anyOf": terminal}},
                                    "additionalProperties": False}
        properties[slot] = {"$ref": f"#/$defs/{key}"}
    return {"type": "object", "$defs": definitions, "properties": properties,
            "required": list(properties), "additionalProperties": False}


def _command(row, slot):
    op = row.pop("op")
    if op in ("Observe", "Reload"):
        return op
    label = row.pop("label")
    if not isinstance(label, str) or not label.strip() or label != label.strip():
        raise PlanFormatError(f"{slot}: copy the exact nonblank label without surrounding spaces")
    if op in _CONTROLS:
        text, value = f"{op} {label}", None
    elif op in (*_FIELDS, "Select"):
        value = row.pop("value")
        if not isinstance(value, str):
            raise ValueError()
        if op == "Fill" and (not value or value != value.strip() or "=" in value):
            op = "FillExact"
        literal = json.dumps(value, ensure_ascii=False) if op == "FillExact" else value
        text = f"{op} {label} = {literal}"
    else:
        raise ValueError()
    kind = "fill" if op == "FillExact" else op.lower()
    try:
        if browser_action(text) != (kind, label, value):
            raise ValueError()
    except ValueError as exc:
        raise PlanFormatError(f"{slot}: use one {op} with an exact label and valid operands") from exc
    return text


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


def decode_plan(raw, slots):
    try:
        groups = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(groups, dict) or groups.keys() != slots.keys():
            raise ValueError()
        rows = []
        for slot, (case, index, mode, expected) in slots.items():
            actions = groups[slot]
            if expected is not None:
                if (not isinstance(actions, dict) or set(actions) != {"before", "last"}
                        or not isinstance(actions["before"], list) or not isinstance(actions["last"], dict)
                        or "expected" in actions["last"]):
                    raise PlanFormatError(f"{slot}: use before and last without overriding the approved result")
                actions = [*actions["before"], dict(actions["last"], expected=expected)]
            if not isinstance(actions, list) or not actions:
                raise ValueError()
            for row in actions:
                if not isinstance(row, dict) or "case" in row or "source_step" in row:
                    raise ValueError()
                if row["engine"] == "browser":
                    command = _command(row, slot)
                    if set(row) != {"engine", "condition", "expected"}:
                        raise ValueError()
                    row["action"] = command
                elif mode == "browser" or row["engine"] != "api":
                    raise ValueError()
                rows.append(dict(row, case=case, source_step=index))
        return json.dumps(rows, ensure_ascii=False)
    except PlanFormatError:
        raise
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise PlanFormatError("Use every slot exactly once with nonempty typed actions and no extra fields") from exc
