"""Translate the application's LangChain text/tool contract to the Responses API."""

import json

from langchain_core.messages import AIMessage, convert_to_openai_messages
from langchain_core.outputs import ChatGeneration, ChatResult


def responses_payload(chat_payload, messages):
    payload = {key: value for key, value in chat_payload.items() if key != "messages"}
    if "stop" in payload:
        raise ValueError("Responses does not support stop sequences")
    payload.update(input=_input_items(messages), store=False)
    effort = payload.pop("reasoning_effort", None)
    if effort is not None:
        # GPT-6 replaces the former minimal effort with low.
        payload["reasoning"] = {"effort": "low" if effort == "minimal" else effort}
    limit = payload.pop("max_completion_tokens", None)
    if limit is not None:
        payload["max_output_tokens"] = limit
    response_format = payload.pop("response_format", None)
    if response_format is not None:
        if response_format["type"] != "json_schema":
            raise ValueError("Only json_schema structured output is supported")
        payload["text"] = {"format": {
            "type": "json_schema", **response_format["json_schema"],
        }}
    if "tools" in payload:
        payload["tools"] = [
            {"type": "function", **tool["function"]}
            for tool in payload["tools"]
        ]
        # Chat Completions defaults to non-strict tools. Preserve optional arguments.
        for tool in payload["tools"]:
            tool.setdefault("strict", False)
    choice = payload.get("tool_choice")
    if isinstance(choice, dict):
        payload["tool_choice"] = {"type": "function", "name": choice["function"]["name"]}
    return payload


def _input_items(messages):
    items = []
    for message in messages:
        # Opaque reasoning state is kept only in the in-memory conversation;
        # never retain plaintext reasoning or request server-side storage.
        if isinstance(message, AIMessage):
            items.extend(message.additional_kwargs.get("responses_reasoning", []))
        for chat in convert_to_openai_messages([message]):
            role, content = chat["role"], chat.get("content")
            if role == "tool":
                items.append({
                    "type": "function_call_output", "call_id": chat["tool_call_id"],
                    "output": content,
                })
                continue
            if content:
                items.append({"role": role, "content": content})
            for call in chat.get("tool_calls", []):
                items.append({
                    "type": "function_call", "call_id": call["id"],
                    "name": call["function"]["name"],
                    "arguments": call["function"]["arguments"],
                })
    return items


def responses_result(response, headers):
    texts, calls, invalid, reasoning = [], [], [], []
    refusal = None
    for item in response.output:
        if item.type == "message":
            for part in item.content:
                if part.type == "output_text":
                    texts.append(part.text)
                elif part.type == "refusal":
                    refusal = part.refusal
        elif item.type == "function_call":
            try:
                arguments = json.loads(item.arguments)
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be an object")
                calls.append({"id": item.call_id, "name": item.name, "args": arguments})
            except (ValueError, TypeError):
                invalid.append({
                    "id": item.call_id, "name": item.name, "args": item.arguments,
                    "error": "Invalid tool arguments",
                })
        elif item.type == "reasoning" and getattr(item, "encrypted_content", None):
            reasoning.append({
                "type": "reasoning", "id": item.id, "summary": [],
                "encrypted_content": item.encrypted_content,
            })
    if response.status != "completed":
        # Do not execute partial tool calls or accept truncated structured output.
        raise ValueError("Model did not complete Responses output")
    usage = response.usage.model_dump() if response.usage else {}
    extra = {}
    if refusal:
        extra["refusal"] = refusal
    if reasoning:
        extra["responses_reasoning"] = reasoning
    usage_metadata = None
    if usage:
        usage_metadata = {key: usage[key] for key in (
            "input_tokens", "output_tokens", "total_tokens",
        )}
        usage_metadata["output_token_details"] = {
            "reasoning": (usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0),
        }
    message = AIMessage(
        content="".join(texts), id=response.id, tool_calls=calls, invalid_tool_calls=invalid,
        additional_kwargs=extra, usage_metadata=usage_metadata,
        response_metadata={
            "id": response.id, "model_name": response.model,
            "finish_reason": "tool_calls" if calls or invalid else "stop",
            "token_usage": usage, "headers": headers,
        },
    )
    return ChatResult(generations=[ChatGeneration(message=message)], llm_output={
        "model_name": response.model, "token_usage": usage,
    })
