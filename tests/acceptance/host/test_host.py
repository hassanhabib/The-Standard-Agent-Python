# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

# Found in the 2026-09-04 principal review (F-20): every host test called a controller by hand, so
# routing, JSON binding, the API-key middleware, content types and the SSE wire could all regress
# while the suite stayed green. These stand the real host up and speak HTTP to it. The agent
# behind the door is a double: the host is the unit here, and the loop has its own suite.

import asyncio
import http.client
import json
from unittest.mock import ANY, call

from standard_agents.models.clients.agents.agent_outcome import AgentOutcome
from standard_agents.models.clients.agents.prompt_request import PromptRequest
from standard_agents.models.orchestrations.agents.agent_status import AgentStatus


async def test_should_round_trip_a_held_run_through_http(
        agent,
        serve_host,
        full_request_document,
        expected_prompt_request,
        held_effect):

    # given: the full V1 request in, a run held on an authority out
    agent.run.return_value = AgentOutcome(
        result="waiting on an authority",
        status=AgentStatus.AWAITING_APPROVAL,
        pending_effect=held_effect)

    expected_response = {
        "result": "waiting on an authority",
        "status": "AwaitingApproval",
        "pendingEffect": {
            "runId": "run-9",
            "callId": "call-7",
            "toolName": "wire",
            "arguments": '{"amount":100}',
            "scope": "account:42",
            "riskLevel": "Irreversible",
            "approvalRequired": True,
            "idempotencyKey": held_effect.idempotency_key,
            "principal": "hassan",
        },
        "failure": None,
    }

    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/runs", full_request_document)

    # then: every field survived the JSON wire in both directions, the pending act included
    assert response.status == 200
    assert response.media_type == "application/json"
    assert response.json() == expected_response
    assert agent.run.call_args_list == [call(expected_prompt_request, cancellation=ANY)]


async def test_should_bind_a_prompt_only_document_with_empty_lists_through_http(agent, serve_host):
    # given: the smallest V1 document a caller can post
    agent.run.return_value = AgentOutcome("the answer", AgentStatus.RESPONDED)
    expected_prompt_request = PromptRequest(prompt="what is owed")

    async with serve_host() as client:
        # when
        response = await client.post(
            "api/V1/agents/runs",
            '{"prompt":"what is owed"}',
            "application/json; charset=utf-8")

    # then: an absent list is an empty one, and an absent option is unset
    assert response.status == 200
    assert agent.run.call_args_list == [call(expected_prompt_request, cancellation=ANY)]


async def test_should_refuse_a_null_field_naming_it_through_http(agent, serve_host):
    # given: a list set to null, which the contract does not allow
    async with serve_host() as client:
        # when
        response = await client.post(
            "api/V1/agents/runs",
            '{"prompt":"what is owed","history":null}',
            "application/json; charset=utf-8")

    # then: 400, naming the field, before any run starts
    assert response.status == 400
    assert "History" in response.text
    agent.run.assert_not_called()


async def test_should_refuse_an_empty_prompt_through_http(agent, serve_host, v1_document):
    async with serve_host() as client:
        # when
        response = await client.post_json("api/V1/agents/runs", v1_document(prompt="   "))

    # then
    assert response.status == 400
    agent.run.assert_not_called()


async def test_should_post_a_prompt_only_run_through_the_convenience_door(agent, serve_host):
    # given: V0 of the wire, untouched by V1; its controller rides the string door
    agent.run.return_value = AgentOutcome("the answer", AgentStatus.RESPONDED)
    expected_response = {"result": "the answer", "status": "Responded"}

    async with serve_host() as client:
        # when
        response = await client.post_json("api/agents/runs", {"prompt": "what is owed"})

    # then
    assert response.status == 200
    assert response.json() == expected_response
    assert agent.run.call_args_list == [call("what is owed", cancellation=ANY)]


async def test_should_answer_a_second_run_on_the_same_connection(agent, serve_host):
    # given: a caller that keeps its connection open between runs, as HTTP/1.1 does by default,
    # and runs that take a moment, so the host is watching the connection while each one runs
    async def run_for_a_moment(*_, **__):
        await asyncio.sleep(0.05)

        return AgentOutcome("the answer", AgentStatus.RESPONDED)

    agent.run.side_effect = run_for_a_moment
    expected_response = {"result": "the answer", "status": "Responded"}

    async with serve_host() as client:
        # when
        statuses_and_bodies = await asyncio.to_thread(
            _post_twice_on_one_connection, client, "api/agents/runs", {"prompt": "what is owed"})

    # then: the watch on the first run's connection is over before the second request is read
    assert statuses_and_bodies == [(200, expected_response), (200, expected_response)]


def _post_twice_on_one_connection(client, path: str, document: dict) -> list:
    connection = http.client.HTTPConnection(
        client.base_url.hostname, client.base_url.port, timeout=10)

    try:
        answers = []

        for _ in range(2):
            connection.request(
                "POST",
                "/" + path,
                body=json.dumps(document).encode("utf-8"),
                headers={"Content-Type": "application/json"})

            response = connection.getresponse()
            answers.append((response.status, json.loads(response.read())))

        return answers
    finally:
        connection.close()
