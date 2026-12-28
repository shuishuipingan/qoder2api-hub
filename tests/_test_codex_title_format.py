"""Codex title conversion. Offline, no credentials required."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import bootstrap, check, declare_suite, finish

P, _ = bootstrap()
declare_suite(__file__, ["qoder_proxy.py"])
schema = {"type": "object", "properties": {"title": {"type": "string",
          "minLength": 1, "maxLength": 36}}, "additionalProperties": False,
          "required": ["title"]}
fmt = {"name": "codex_output_schema", "strict": True, "type": "json_schema",
       "schema": schema}
prompt = "Generate a concise, single-line task title of at most 36 characters.\n\nUser prompt:\n测试"
payload = {"model": "auto", "instructions": "Use Chinese.", "stream": True,
           "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}],
           "tools": [{"type": "function", "name": "example", "parameters": {"type": "object"}}],
           "text": {"format": fmt}}
original = copy.deepcopy(payload)
chat = P.responses_to_chat(payload)
system = chat["messages"][0]["content"]
check("caller instructions preserved", system.startswith("Use Chinese."))
check("exact contract forwarded", json.loads(system.split("(JSON Schema): ")[1]) == schema)
check("user prompt preserved", chat["messages"][-1]["content"] == prompt)
check("tools preserved", chat["tools"] == original["tools"])
check("no mutation", payload == original)
check("no false ignored warning", "text" not in P._RESPONSES_IGNORED_ONCE)
plain = dict(payload, instructions=None, stream=False)
check("without instructions", "JSON Schema" in P.responses_to_chat(plain)["messages"][0]["content"])
indented = dict(payload, instructions="  Keep indentation.\n")
check("preserve leading whitespace", P.responses_to_chat(indented)["messages"][0]["content"]
      .startswith(indented["instructions"]))
for name, changes in [
        ("missing task", {"input": [{"role": "user", "content": prompt.split("测试")[0]}]}),
        ("assistant message", {"input": [{"role": "assistant", "content": prompt}]}),
        ("normal task", {"input": [{"role": "user", "content": "Write a story"}]}),
        ("other schema", {"text": {"format": dict(fmt, schema=dict(schema, description="other"))}}),
        ("other format", {"text": {"format": {"type": "text"}}}),
        ("non-strict", {"text": {"format": dict(fmt, strict=False)}}),
        ("no format", {"text": None})]:
    result = P.responses_to_chat(dict(payload, **changes))
    check(name, result["messages"][0]["content"] == "Use Chinese.")
finish()
