"""Client-side tool discovery for Responses. No network or credentials."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import bootstrap, check, declare_suite, finish

P, _ = bootstrap()
declare_suite(__file__, ["qoder_proxy.py"])
tool = {"type": "tool_search", "execution": "client", "parameters": {
    "type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}
args = {"query": "local calculator", "limit": 2}
call = {"index": 0, "type": "function", "id": "call_1",
        "function": {"name": "tool_search", "arguments": json.dumps(args)}}
obj = {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}

def namespace(name):
    return {"type": "namespace", "name": name, "tools": [
        {"type": "function", "name": "run", "parameters": {"type": "object"}}]}

def frame(fn, finish=None):
    tc = {"index": 0, "id": "call_1", "type": "function", "function": fn}
    return ("data: " + json.dumps({"choices": [{"index": 0,
        "delta": {"tool_calls": [tc]}, "finish_reason": finish}]})).encode()

payload = {"model": "auto", "tools": [tool], "input": []}
chat = P.responses_to_chat(payload)
check("client discovery declared", P._client_search(payload))
check("schema preserved", chat["tools"][0]["parameters"] == tool["parameters"])
check("ordinary function stays a function",
      P.chat_to_response(obj, "auto")["output"][0]["type"] == "function_call")
item = P.chat_to_response(obj, "auto", client_search=True)["output"][0]
check("search request returned to client", item["type"] == "tool_search_call"
      and item["arguments"] == args and item["call_id"] == "call_1")
frames = [frame({"name": "tool_search", "arguments": '{"query":'}),
          frame({"arguments": '"local calculator","limit":2}'}, "tool_calls")]
events = [json.loads(line[6:]) for b in P.stream_responses_events(
    iter(frames), "auto", {"client_search": True, "usage": None})
    for line in b.decode().splitlines() if line.startswith("data: {")]
items = [e["item"] for e in events if e["type"].startswith("response.output_item.")]
check("stream discovery maintains id", len(items) == 2 and items[0]["id"] == items[1]["id"])
check("no ordinary argument deltas", not any("function_call_arguments" in e["type"] for e in events))
check("split JSON arguments reconstructed", items[-1]["arguments"] == args)
check("terminal output matches done", events[-1]["response"]["output"] == [items[-1]])
result = {"type": "tool_search_output", "execution": "client", "call_id": "call_1",
          "status": "completed", "tools": [namespace("calculator")]}
payload["input"] = [item, result]
chat = P.responses_to_chat(payload)
check("new definition loaded", chat["_qd_tool_ns"]["run"] == "calculator")
check("tool history paired", chat["messages"][0]["tool_calls"][0]["id"]
      == chat["messages"][1]["tool_call_id"] == "call_1")
payload["tools"].append(namespace("editor"))
payload["input"].append({"type": "function_call", "name": "run", "namespace": "calculator",
                         "call_id": "call_2", "arguments": "{}"})
original = json.dumps(payload)
chat = P.responses_to_chat(payload)
alias = chat["messages"][-1]["tool_calls"][0]["function"]["name"]
check("distinct names across namespaces", alias != "run" and alias in P._tool_names_from_payload(chat))
check("restore discovered tool identity", P._stamp_tool_namespace(
    {"name": alias}, chat["_qd_tool_ns"]) == {"name": "run", "namespace": "calculator"})
check("source unchanged", json.dumps(payload) == original)
check("no cross-request tool leakage", len(P.responses_to_chat(
    {"model": "auto", "tools": [tool], "input": []})["tools"]) == 1)


def stream_items(chunks, **options):
    holder = dict(options, client_search=True)
    events = (json.loads(line[6:]) for b in P.stream_responses_events(iter(chunks), "auto", holder)
              for line in b.decode().splitlines() if line.startswith("data: {"))
    return [e["item"] for e in events if e["type"].startswith("response.output_item.")]


late = stream_items([frame({"arguments": '{"query":'}), frame({
    "name": "tool_search", "arguments": '"calc"}'}, "tool_calls")])
check("late tool name still yields a search call", len(late) == 2
      and all(t["type"] == "tool_search_call" for t in late)
      and late[-1]["arguments"] == {"query": "calc"})
try:
    stream_items([frame({"arguments": "{}"}, "tool_calls")])
except P.EmptyToolEcho as exc:
    check("missing name rejected", exc.kind == "missing_tool_name")
else:
    check("missing name rejected", False)
ns_map = chat["_qd_tool_ns"]
restored = stream_items([frame({"name": alias, "arguments": "{}"}, "tool_calls")], tool_ns=ns_map)
check("restore namespace in added and done", len(restored) == 2 and all(
    t.get("namespace") == "calculator" and t.get("name") == "run" for t in restored))
tag = {"choices": [{"message": {"content": "<tool_call> %s {} </tool_call>" % alias}}]}
tag_item = P.chat_to_response(tag, "auto", ns_map=ns_map, allowed_names={alias},
                              client_search=True)["output"][0]
check("restore namespace for text fallback", tag_item.get("namespace") == "calculator"
      and tag_item.get("name") == "run", tag_item)
extra = {"type": "additional_tools", "tools": [namespace("editor")]}
mixed = P.responses_to_chat(dict(payload, tools=[tool], input=[extra, item, result]))
check("additional tools also reserve names", len(P._tool_names_from_payload(mixed)) == 3)
finish()
