"""The Monitor's two downloads for one finished request: the body as readable JSON, and the same request as a
Markdown page that reads in an editor. Both come from the record the server already holds in memory (Service
.begin_request); nothing here reads or writes a file, so both are lost at a restart like the bodies themselves.

The request's own body arrives with "input" as a JSON *string*, so the whole prompt is one escaped line. Here it is
expanded into a real object. The "id" the URL asked for is the key the server stores the body under; the "id" field
inside the body is a different uuid the request monitor keeps for itself. Same request, two ids, so both are shown.
"""
from __future__ import annotations

import datetime
import json


def _inner(rec):
    """The request as sent, parsed. None when "input" is not the JSON the server pretty-printed into the record."""
    if not isinstance(rec.get("input"), str):
        return None
    try:
        return json.loads(rec["input"])
    except (ValueError, TypeError):
        return None


def _ts(x):
    try:
        return datetime.datetime.fromtimestamp(float(x)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return str(x)


def _short(v, n=160):
    s = " ".join(str(v).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def pretty_json(rec, url_id):
    """The body as JSON a person can read: "input" expanded, and a note saying which id is which."""
    inner = _inner(rec)
    out = dict(rec)
    if inner is not None:
        out["input"] = inner
    out["_note"] = ("'input' was a JSON string when the server returned it; here it is expanded into an object. "
                    "The 'id' field is the request monitor's own uuid, not the one in the URL (" + str(url_id) +
                    "). Everything else is verbatim.")
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def _fence(text, lang=""):
    longest = max((len(r) for r in text.split("\n")), default=0)
    tick = "````" if longest > 40 else "```"
    return tick + lang + "\n" + text.rstrip() + "\n" + tick


def _pretty(value):
    """A JSON string, pretty-printed; anything else, left alone."""
    if isinstance(value, str):
        try:
            return json.dumps(json.loads(value), indent=2, ensure_ascii=False)
        except (ValueError, TypeError):
            return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=2, ensure_ascii=False)
    return value


def _text_of(content):
    """The words of a message's content, however the API sent them: a string, or a list of parts."""
    if isinstance(content, str):
        return content
    out = []
    for p in content or []:
        if isinstance(p, str):
            out.append(p)
        elif isinstance(p, dict):
            out.append(p.get("text") or p.get("thinking") or "")
    return "".join(out)


def _view(inner):
    """The prompt as one shape for all three APIs, so one page renders a chat request as well as a Responses one.
    Chat Completions and Messages both spell it "messages"; Responses spells it "input"."""
    items = inner.get("input")
    if not isinstance(items, list):
        items = inner.get("messages")
    rows, ins = [], inner.get("instructions") or _text_of(inner.get("system")) or ""
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        kind, role = it.get("type") or "message", it.get("role") or ""
        if kind == "message":
            text, blocks = _text_of(it.get("content")), it.get("content")
            rows.append({"kind": kind, "role": role, "text": text,
                         "traffic": isinstance(blocks, list) and any(
                             isinstance(b, dict) and b.get("type") in ("tool_use", "tool_result")
                             for b in blocks)})
            for b in blocks if isinstance(blocks, list) else []:   # Anthropic: calls and results ride as content blocks
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    rows.append({"kind": "tool_call", "role": "", "name": b.get("name"), "call_id": b.get("id"),
                                 "args": b.get("input")})
                elif isinstance(b, dict) and b.get("type") == "tool_result":
                    rows.append({"kind": "tool_output", "role": "", "call_id": b.get("tool_use_id"),
                                 "text": _text_of(b.get("content"))})
        elif kind in ("function_call", "custom_tool_call"):
            rows.append({"kind": kind, "role": "", "name": it.get("name"), "call_id": it.get("call_id"),
                         "args": it.get("arguments") or it.get("input") or ""})
        elif kind == "function_call_output":
            rows.append({"kind": kind, "role": "", "call_id": it.get("call_id"), "text": _text_of(it.get("output"))})
        elif role == "tool":                                  # chat: the result of a call the model asked for
            rows.append({"kind": "tool_output", "role": role, "call_id": it.get("tool_call_id"),
                         "text": _text_of(it.get("content"))})
        else:
            rows.append({"kind": kind, "role": role, "text": _text_of(it.get("content"))})
            for tc in it.get("tool_calls") or []:             # chat: the calls ride on the assistant's own item
                fn = tc.get("function") or {}
                rows.append({"kind": "tool_call", "role": "", "name": fn.get("name"), "call_id": tc.get("id"),
                             "args": fn.get("arguments") or ""})
    return {"instructions": ins, "items": rows, "tools": inner.get("tools") or []}


def _calls(rec):
    """The tool calls this request made, as (name, arguments) pairs. Empty when the turn answered in words."""
    out = []
    for c in rec.get("tool_calls") or []:
        if isinstance(c, dict):
            out.append((str(c.get("name") or "(unnamed)"), c.get("arguments") or ""))
    return out


def reading_markdown(rec, url_id):
    """The same request as a Markdown page: what it cost, the answer, then the whole prompt item by item."""
    inner = _inner(rec)
    u = rec.get("usage") or {}
    calls = _calls(rec)

    L = []
    add = L.append
    add("# Strata request " + url_id)
    add("")
    add("Served by `GET /api/request-body?id=" + url_id + "&format=md`. Nothing here is written by the server: the "
        "bodies live in its memory while it runs and are dropped at a restart.")
    add("")

    add("## Request")
    add("")
    add("| | |")
    add("| --- | --- |")
    add("| id (in the URL) | `" + url_id + "` |")
    add("| id (in the body) | `" + str(rec.get("id")) + "` |")
    add("| endpoint | `" + str(rec.get("path")) + "` |")
    add("| model | `" + str(rec.get("model")) + "` |")
    add("| state | `" + str(rec.get("state")) + "` |")
    add("| streaming | " + str(rec.get("stream")) + " |")
    add("| HTTP status | " + str(rec.get("http_status")) + " |")
    add("| started | " + _ts(rec.get("started_at")) + " |")
    add("| finished | " + _ts(rec.get("finished_at")) + " |")
    for k in ("queue_s", "load_s", "first_token_s", "wallclock_s"):
        if rec.get(k) is not None:
            add("| " + k + " | " + str(rec[k]) + " s |")
    if u:
        cached = (u.get("input_tokens_details") or {}).get("cached_tokens")
        add("| input tokens | " + str(u.get("input_tokens")) + " (cached " + str(cached) + ") |")
        add("| output tokens | " + str(u.get("output_tokens")) + " (reasoning " +
            str((u.get("output_tokens_details") or {}).get("reasoning_tokens", 0)) + ") |")
        add("| total tokens | " + str(u.get("total_tokens")) + " |")
    add("")

    add("## Answer")
    add("")
    out = rec.get("output") or ""
    if out:
        add(_fence(out))
    elif calls:
        add("The model answered with tool calls, not words. Nothing was lost: a turn that calls a tool emits no "
            "answer text at all.")
    else:
        add("> **Nothing recorded.** The usage block says " + str(u.get("output_tokens", "?")) + " output tokens "
            "were produced and the state is `" + str(rec.get("state")) + "`, so the model did answer. The text "
            "itself was not kept — a stream that was cut short, or an engine that sent no text.")
    add("")

    r = rec.get("reasoning") or ""
    if r:
        add("**Reasoning that was kept:**")
        add("")
        add(_fence(r))
        add("")

    if calls:
        add("### Tool calls")
        add("")
        for n, (name, args) in enumerate(calls):
            add("**[" + str(n) + "] " + name + "**")
            add("")
            add(_fence(_pretty(args) if args else "{}"))
            add("")

    if inner is None:
        add("## The request as sent")
        add("")
        add("`input` was not JSON, so it is shown as-is below.")
        add("")
        add(_fence(str(rec.get("input"))))
        add("")
    else:
        v = _view(inner)
        items, tools = v["items"], v["tools"]
        add("## Contents of this file")
        add("")
        add("The request sent " + (format(len(v["instructions"]), ",") + " characters of `instructions` plus "
                                   if v["instructions"] else "") + str(len(items)) + " items and " + str(len(tools)) +
            (" tool definition." if len(tools) == 1 else " tool definitions."))
        add("")
        add("| # | kind | role | size | first line |")
        add("| --- | --- | --- | --- | --- |")
        for n, it in enumerate(items):
            text = it.get("text") or it.get("name") or ""
            add("| " + str(n) + " | `" + it["kind"] + "` | " + (it.get("role") or "–") + " | " +
                (format(len(text), ",") if text else "–") + " | " + (_short(text) or "–") + " |")
        add("")

        ins = v["instructions"]
        if ins:
            add("## Instructions (the system prompt)")
            add("")
            add(format(len(ins), ",") + " characters.")
            add("")
            add(_fence(ins))
            add("")

        add("## The conversation")
        add("")
        for n, it in enumerate(items):
            kind = it["kind"]
            add("### [" + str(n) + "] `" + kind + "`" + (" — " + it["role"] if it.get("role") else ""))
            add("")
            if kind == "message":
                if it.get("text"):
                    add(_fence(it["text"]))
                    add("")
                elif it.get("traffic"):               # Anthropic carries the call in the turn's own blocks
                    add("_This turn carried the tool call or result shown next; it has no words of its own._")
                    add("")
                else:
                    add("_No text was recorded for this item._")
                    add("")
            elif kind in ("function_call", "custom_tool_call", "tool_call"):
                add("**" + str(it.get("name")) + "** · call id `" + str(it.get("call_id") or "?") + "`")
                add("")
                add(_fence(_pretty(it.get("args")) or "{}"))
                add("")
            elif kind in ("function_call_output", "tool_output"):
                add("Result for call id `" + str(it.get("call_id") or "?") + "`")
                add("")
                add(_fence(_pretty(it.get("text")) or ""))
                add("")
            else:
                add("_No text was recorded for this item._")
                add("")

        if tools:
            add("## Tools offered")
            add("")
            add("| name | description |")
            add("| --- | --- |")
            for t in tools:
                fn = t.get("function", t)
                add("| `" + str(fn.get("name", "?")) + "` | " + (_short(fn.get("description", ""), 200) or "–") + " |")
            add("")
            add("Full definitions are in the JSON download, under `input.tools`.")
            add("")

    return "\n".join(L)