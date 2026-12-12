"""Compare a confirmed address with the resolved customer's Housecall Pro addresses."""

import json
import sys
import unicodedata

REQUIRED_FIELDS = ("street", "locality", "country")
OPTIONAL_FIELDS = ("region", "postal_code", "unit")


def normalized_fields(address):
    if not isinstance(address, dict):
        raise ValueError("Address must be an object")
    fields = {}
    for field in REQUIRED_FIELDS + OPTIONAL_FIELDS:
        if field not in address:
            continue
        value = address[field]
        if value is None and field in OPTIONAL_FIELDS:
            fields[field] = None
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a nonempty string or explicitly not applicable")
        fields[field] = " ".join(unicodedata.normalize("NFC", value).lower().split())
    return fields


def match_address(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("candidates"), list):
        raise ValueError("Provide a confirmed address and a candidates list")
    target = normalized_fields(payload.get("confirmed"))
    if len(target) != len(REQUIRED_FIELDS + OPTIONAL_FIELDS):
        return {"status": "insufficient_input"}
    require_service_type = payload.get("require_service_type", False)
    if not isinstance(require_service_type, bool):
        raise ValueError("require_service_type must be a boolean")

    exact = set()
    incomplete = False
    seen = {}
    conflicting_ids = set()
    possible_ids = set()
    for candidate in payload["candidates"]:
        fields = normalized_fields(candidate)
        address_id = candidate.get("address_id")
        if not isinstance(address_id, str) or not address_id or address_id != address_id.strip():
            raise ValueError("Every candidate must have its original address_id")
        address_type = candidate.get("type")
        if address_type not in (None, "service", "billing"):
            raise ValueError("Address type must be service or billing when supplied")
        previous_fields, previous_type = seen.get(address_id, ({}, None))
        if any(field in previous_fields and previous_fields[field] != value for field, value in fields.items()):
            conflicting_ids.add(address_id)
        if previous_type and address_type and previous_type != address_type:
            conflicting_ids.add(address_id)
        seen[address_id] = ({**previous_fields, **fields}, address_type or previous_type)
        if address_type == "billing":
            continue
        if any(target[field] != value for field, value in fields.items()):
            continue
        possible_ids.add(address_id)
        if len(fields) == len(target) and (not require_service_type or address_type == "service"):
            exact.add(address_id)
        else:
            incomplete = True

    if len(exact) > 1 or (exact and incomplete) or possible_ids & conflicting_ids:
        return {"status": "ambiguous"}
    if incomplete:
        return {"status": "insufficient_input"}
    if exact:
        return {"status": "match", "address_id": exact.pop()}
    return {"status": "no_match"}


def main():
    try:
        result = match_address(json.load(sys.stdin))
    except (ValueError, TypeError):
        print(json.dumps({"status": "invalid_input"}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
