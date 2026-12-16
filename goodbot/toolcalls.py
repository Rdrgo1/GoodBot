"""Extract tool calls from model replies, native or written as text.

Small local models often print a tool call as text instead of using the
API's tool_calls field, e.g. `<tool_call>{"name": ..., "arguments": {...}}</tool_call>`.
GoodBot accepts those too, so the user is not left with a reply that only
*describes* an action. Anything that looks like a tool call but cannot be
decoded becomes a ParseProblem, which is reported back to the model.
"""

import json
import re

THINK_BLOCK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
TAGGED = re.compile(r"<(tool_call|tools|function_call|tool)>(.*?)(</\1>|$)", re.DOTALL)
FENCED = re.compile(r"```(?:json|tool_call|tool)?\s*\n(.*?)```", re.DOTALL)


class ParseProblem(Exception):
    """Text that was meant as a tool call but could not be decoded."""


def split_thinking(text: str) -> tuple:
    """Separate reasoning from the answer. Returns (answer, reasoning).

    Handles <think>...</think> blocks and also a lone closing </think>: some
    "thinking-only" models get the opening tag from their prompt template, so
    their content starts with bare reasoning and ends it with </think>.
    """
    text = text or ""
    reasoning = []
    if "</think>" in text and "<think>" not in text.split("</think>", 1)[0]:
        head, text = text.split("</think>", 1)
        reasoning.append(head)
    for match in THINK_BLOCK.finditer(text):
        reasoning.append(match.group(0)[7:].replace("</think>", ""))
    return THINK_BLOCK.sub("", text).strip(), "\n".join(r.strip() for r in reasoning if r.strip())


def strip_thinking(text: str) -> str:
    """Return the answer without any reasoning blocks."""
    return split_thinking(text)[0]


def decode_arguments(raw):
    """Return arguments as a dict; JSON strings are decoded. Raises ParseProblem."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw) if raw.strip() else {}
        except ValueError as error:
            raise ParseProblem(f"tool arguments are not valid JSON: {error}") from None
        if isinstance(value, dict):
            return value
    raise ParseProblem("tool arguments must be a JSON object")


def native_calls(message: dict) -> list:
    """Return [(name, arguments_or_ParseProblem)] from an API message's tool_calls."""
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        name = function.get("name") or ""
        try:
            calls.append((name, decode_arguments(function.get("arguments"))))
        except ParseProblem as problem:
            calls.append((name, problem))
    return calls


def _objects(text):
    """Yield every top-level JSON object or array that can be decoded from text."""
    decoder = json.JSONDecoder()
    index = 0
    while True:
        starts = [i for i in (text.find("{", index), text.find("[", index)) if i >= 0]
        if not starts:
            return
        start = min(starts)
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            index = start + 1
            continue
        yield value
        index = end


def _as_call(value, known):
    if not isinstance(value, dict):
        return None
    if isinstance(value.get("function"), dict):  # {"function": {"name":..., "arguments":...}}
        value = value["function"]
    name = value.get("name") or value.get("tool")
    if not isinstance(name, str) or name not in known:
        return None
    raw = value.get("arguments", value.get("parameters", value.get("args")))
    try:
        return name, decode_arguments(raw)
    except ParseProblem as problem:
        return name, problem


def text_calls(content: str, known) -> tuple:
    """Find tool calls written as text. Returns (calls, remaining_text).

    Raises ParseProblem when a tagged tool-call block contains no decodable call.
    """
    content = strip_thinking(content)
    calls = []
    spans = []
    for match in TAGGED.finditer(content):
        found = [c for v in _objects(match.group(2)) for c in _flatten(v, known)]
        if not found:
            raise ParseProblem(f"could not decode the <{match.group(1)}> block as a JSON tool call")
        calls += found
        spans.append(match.span())
    if not calls:
        for match in FENCED.finditer(content):
            found = [c for v in _objects(match.group(1)) for c in _flatten(v, known)]
            if found:
                calls += found
                spans.append(match.span())
    if not calls:
        stripped = content.strip()
        if stripped.startswith(("{", "[")):
            found = [c for v in _objects(stripped) for c in _flatten(v, known)]
            if found:
                return found, ""
    remaining = content
    for start, end in reversed(spans):
        remaining = remaining[:start] + remaining[end:]
    return calls, remaining.strip()


def _flatten(value, known):
    items = value if isinstance(value, list) else [value]
    return [call for call in (_as_call(item, known) for item in items) if call]
