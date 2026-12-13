import asyncio
import json

import httpx
import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool

from app.core.openai_models import ChatOpenAI
from tests.test_openai_models import Answer, Capture


def response(text='{"answer":"ok"}', *, output=None, status="completed", response_id="resp-test"):
    return httpx.Response(200, headers={
        "x-request-id": "req-test", "private-header": "SECRET_HEADER",
    }, json={
        "id": response_id, "object": "response", "created_at": 0,
        "model": "gpt-6-luna", "status": status,
        "output": output if output is not None else [{
            "id": "msg-test", "type": "message", "role": "assistant", "status": status,
            "content": [{"type": "output_text", "text": text, "annotations": []}],
        }],
        "usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30,
                  "input_tokens_details": {"cached_tokens": 0},
                  "output_tokens_details": {"reasoning_tokens": 5}},
    })


def test_responses_structured_output_options_usage_and_callbacks():
    async def scenario():
        capture = Capture()

        def handler(request):
            assert request.url.path == "/v1/responses"
            payload = json.loads(request.content)
            assert payload["model"] == "gpt-6-luna"
            assert payload["store"] is False
            assert payload["reasoning"] == {"effort": "low"}
            assert payload["max_output_tokens"] == 1200
            assert payload["input"][-1] == {"role": "user", "content": "Hello"}
            assert "messages" not in payload and "response_format" not in payload
            schema = payload["text"]["format"]
            assert schema["type"] == "json_schema" and schema["strict"] is True
            assert schema["schema"]["required"] == ["answer"]
            return response()

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = ChatOpenAI(
                model="gpt-6-luna", api_key="PRIVATE_KEY", reasoning_effort="minimal",
                max_tokens=1200, include_response_headers=True, http_async_client=client,
            )
            result = await model.with_structured_output(Answer, include_raw=True).ainvoke(
                [("system", "Return JSON"), ("human", "Hello")],
                config={"callbacks": [capture]},
            )
            assert not client.is_closed
        assert result["parsed"] == Answer(answer="ok")
        assert result["raw"].usage_metadata["output_token_details"]["reasoning"] == 5
        assert result["raw"].response_metadata["headers"] == {"x-request-id": "req-test"}
        assert len(capture.responses) == 1
        assert "PRIVATE_KEY" not in str(capture.responses)
        assert "SECRET_HEADER" not in str(capture.responses)

    asyncio.run(scenario())


def test_real_agent_preserves_call_ids_outputs_and_opaque_state():
    @tool
    def read_notice(section: str = "all") -> str:
        """Read the notice section."""
        return "notice evidence: " + section

    async def scenario():
        requests = []

        def handler(request):
            payload = json.loads(request.content)
            requests.append(payload)
            assert payload["tools"][0]["name"] == "read_notice"
            assert payload["tools"][0]["strict"] is False
            if len(requests) == 1:
                return response(output=[{
                    "id": "rs-test", "type": "reasoning",
                    "summary": [{"type": "summary_text", "text": "PRIVATE_REASONING"}],
                    "encrypted_content": "opaque-state",
                }, {
                    "id": "fc-test", "type": "function_call", "call_id": "call-test",
                    "name": "read_notice", "arguments": "{}", "status": "completed",
                }])
            assert payload["input"][-1] == {
                "type": "function_call_output", "call_id": "call-test",
                "output": "notice evidence: all",
            }
            assert payload["input"][-2]["call_id"] == "call-test"
            assert payload["input"][-3] == {
                "id": "rs-test", "type": "reasoning", "summary": [],
                "encrypted_content": "opaque-state",
            }
            assert "PRIVATE_REASONING" not in json.dumps(payload)
            return response("done", response_id="resp-done")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = ChatOpenAI(model="gpt-6-luna", api_key="test", http_async_client=client)
            result = await create_agent(model=model, tools=[read_notice]).ainvoke({
                "messages": [("user", "Read the notice")],
            })
        assert result["messages"][-1].content == "done"
        assert "PRIVATE_REASONING" not in str(result)
        assert len(requests) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("output,status", [
    (None, "incomplete"), (None, "failed"),
    ([{"type": "message", "id": "msg-refusal", "role": "assistant",
       "content": [{"type": "refusal", "refusal": "refused"}]}], "completed"),
])
def test_truncation_failure_and_refusal_are_not_valid_structured_results(output, status):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: response(output=output, status=status),
        )) as client:
            model = ChatOpenAI(model="gpt-6-luna", api_key="test", http_async_client=client)
            with pytest.raises(ValueError):
                await model.with_structured_output(Answer).ainvoke("test")

    asyncio.run(scenario())


def test_forced_tools_and_invalid_arguments_keep_the_existing_contract():
    async def scenario():
        def handler(request):
            payload = json.loads(request.content)
            assert payload["tool_choice"] == {"type": "function", "name": "read_notice"}
            assert payload["parallel_tool_calls"] is False
            return response(output=[{
                "type": "function_call", "id": "fc-invalid", "call_id": "call-invalid",
                "name": "read_notice", "arguments": "[]", "status": "completed",
            }])

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = ChatOpenAI(model="gpt-6-luna", api_key="test", http_async_client=client)
            result = await model.bind_tools([{
                "type": "function", "function": {"name": "read_notice",
                "parameters": {"type": "object", "properties": {}}},
            }], tool_choice={"type": "function", "function": {"name": "read_notice"}},
                parallel_tool_calls=False).ainvoke("test")
        assert not result.tool_calls
        assert result.invalid_tool_calls[0]["id"] == "call-invalid"

    asyncio.run(scenario())
