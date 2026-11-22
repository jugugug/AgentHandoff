"""Read a bounded, consistent prefix of a native log without changing the source."""
import io
import json
import os
from generator import require
from snapshot import message_record, text_part

LIMIT = 128 * 1024 * 1024


def frozen_bytes(path):
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        require(0 < size <= LIMIT, "Source is empty or exceeds 128 MiB.")
        data = stream.read(size)
        require(len(data) == size, "Source truncated during capture.")
        stream.seek(0)
        for start in range(0, size, 65536):
            block = data[start:start + 65536]
            require(stream.read(len(block)) == block, "Source changed during capture.")
        return data


def decode_json(raw):
    def unique_fields(pairs):
        obj = {}
        for key, value in pairs:
            require(key not in obj, f"Duplicate source JSON field: {key}")
            obj[key] = value
        return obj
    return json.loads(raw, object_pairs_hook=unique_fields)


def rows(data):
    require(data.endswith(b"\n"), "Incomplete final JSONL record.")
    for number, line in enumerate(io.BytesIO(data), 1):
        try:
            row = decode_json(line.decode("utf-8"))
        except ValueError as exc:
            raise ValueError(f"Invalid JSONL at line {number}") from exc
        require(isinstance(row, dict), f"Invalid record at line {number}")
        yield row


def add_record(records, position, identifier, role, blocks, excluded, nontext):
    require(isinstance(blocks, list), "Expected content block array.")
    parts = []
    for index, block in enumerate(blocks, 1):
        kind = block["type"]
        if kind == "text":
            part = text_part(index, block["text"])
            parts.append(part)
        else:
            require(kind in nontext, f"Unsupported content block: {kind}")
            excluded[kind] += 1
    if any(part['text'] for part in parts):
        records.append(message_record(position, identifier, role, parts))
    else:
        excluded["messagesWithoutText"] += 1
