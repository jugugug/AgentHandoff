"""Shared Markdown text and frozen-message evidence checks."""
import html
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def line(value):
    require(isinstance(value, str) and value.strip() and value.splitlines() == [value],
            "Expected nonempty single-line text.")
    return re.sub(r"([\\`*_\[\]<>#!|~])", r"\\\1", html.escape(value, quote=False))


def items(values):
    require(isinstance(values, list), "Expected an array.")
    return [line(value) for value in values]


def evidence_offset(ref, files, root, cache):
    require(isinstance(ref, dict) and set(ref) == {"file", "messageId", "itemPosition", "partPosition",
            "role", "start", "quote", "relation"}, "Invalid evidence fields.")
    filename = ref["file"]
    require(isinstance(filename, str) and filename in files, "Unknown evidence file.")
    require(isinstance(ref["quote"], str) and ref["quote"].strip(), "Empty evidence quote.")
    require(all(type(ref[k]) is int for k in ("itemPosition", "partPosition", "start")) and
            ref["start"] >= 0, "Invalid evidence coordinates.")
    require(ref["relation"] in {"proposal", "request", "confirmation", "revision", "rejection", "context"},
            "Unknown evidence relation.")
    turn = files[filename]
    spans = [span for span in turn["spans"] if all(span[k] == ref[k] for k in
             ("messageId", "itemPosition", "partPosition", "role"))]
    require(len(spans) == 1, "Evidence must identify one exact role and message part.")
    span = spans[0]
    quote = ref["quote"].encode("utf8")
    start = ref["start"]
    require(start + len(quote) <= span["length"], "Evidence extends beyond its part.")
    if filename not in cache:
        cache[filename] = (root / turn["file"]).read_bytes()
    offset = span["offset"] + start
    require(cache[filename][offset:offset + len(quote)] == quote, "Evidence quote differs from source.")
    return offset
