# ---------------------------------------------------------------
# Copyright (c) Hassan Habib All rights reserved.
# Licensed under the The Standard Software License (TSSL)
# ---------------------------------------------------------------

"""The streamed doors' frame: one server-sent event per agent stream event.

The kind is the event name so a consumer can switch on it, the content is the data. Filtering
the stream to Response events equals what the batched door returns: the parity the loop
guarantees, carried out to the protocol.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator

from xeption import Xeption

from standard_agents.models.clients.agents.agent_failure_category import AgentFailureCategory
from standard_agents.models.clients.agents.agent_failure_codes import AgentFailureCodes
from standard_agents.models.clients.agents.agent_stream_event import AgentStreamEvent

# CR, LF and CRLF all end a line in server-sent events; CRLF first so it splits as one.
_LINE_TERMINATORS = re.compile(r"\r\n|\n|\r")


async def to_server_sent_events(
        stream_events: AsyncIterator[AgentStreamEvent],
        *,
        cancellation: asyncio.Event | None = None) -> AsyncIterator[str]:
    """Every event as a frame, and a faulted run's end as one Error frame (SPEC.md 4.14.3).

    The status line went with the first frame, so a fault can only change how the stream ends:
    with a frame that says why, never with the connection cut. A caller who left is not written
    to, since there is no one to read it.
    """
    try:
        async for stream_event in stream_events:
            yield to_server_sent_event(stream_event)
    except Exception as fault:
        if cancellation is not None and cancellation.is_set():
            return

        yield to_error_frame(fault)


def to_error_frame(fault: Exception) -> str:
    """The Error frame: the reason as data, and the failure record (SPEC.md 3.6) as a field.

    An SSE client ignores a field it does not know, so one that reads only the event name and
    its data still reads the reason.
    """
    category = _category_of(fault)

    code = (
        AgentFailureCodes.DEPENDENCY_FAILED
        if category in (AgentFailureCategory.DEPENDENCY, AgentFailureCategory.DEPENDENCY_VALIDATION)
        else AgentFailureCodes.RUN_FAILED)

    message = _deepest_own_message_of(fault)

    frame = ["event: Error\n"]
    frame.extend(f"data: {message_line}\n" for message_line in _LINE_TERMINATORS.split(message))

    failure = json.dumps(
        {"category": _pascal_case(category.name), "code": code, "message": message},
        separators=(",", ":"),
        ensure_ascii=False)

    frame.append(f"failure: {failure}\n\n")

    return "".join(frame)


def _category_of(fault: Exception) -> AgentFailureCategory:
    """The outermost exception's category, which every layer already chose."""
    name = type(fault).__name__

    if name.endswith("DependencyValidationException"):
        return AgentFailureCategory.DEPENDENCY_VALIDATION

    if name.endswith("ValidationException"):
        return AgentFailureCategory.VALIDATION

    if name.endswith("DependencyException"):
        return AgentFailureCategory.DEPENDENCY

    return AgentFailureCategory.SERVICE


def _deepest_own_message_of(fault: Exception) -> str:
    """The deepest sentence of the agent's own: the most specific, never a native text."""
    message = fault.message if isinstance(fault, Xeption) else "The run failed."
    inner = fault.inner_exception if isinstance(fault, Xeption) else None

    while isinstance(inner, Xeption):
        message = inner.message
        inner = inner.inner_exception

    return message


def _pascal_case(name: str) -> str:
    return "".join(word.capitalize() for word in name.split("_"))


def to_server_sent_event(stream_event: AgentStreamEvent) -> str:
    """One frame, in the shape the SSE specification reads.

    The kind as the event name, one "data:" line per line of content, then the blank line that
    ends the event. A content line left unprefixed is read as a field, and a blank line inside
    the content ends the event early, which is what a multi-line answer, the normal case, used
    to do (principal review 2026-09-04, F-11). The consumer joins the data lines back with a
    newline.
    """
    event_name = "".join(word.capitalize() for word in stream_event.type.name.split("_"))
    content_lines = _LINE_TERMINATORS.split(stream_event.content)

    frame = [f"event: {event_name}\n"]
    frame.extend(f"data: {content_line}\n" for content_line in content_lines)

    # A signal rides its Status frame as a field of its own, one line of JSON (SPEC.md 4.14.2).
    # An SSE client ignores a field it does not know, so one that reads only the event name and
    # its data reads exactly what it read before.
    if stream_event.signal is not None:
        frame.append(f"signal: {_signal_json(stream_event)}\n")

    frame.append("\n")

    return "".join(frame)


def _signal_json(stream_event: AgentStreamEvent) -> str:
    """The signal in camelCase, compact, as the C# host writes it."""
    signal = stream_event.signal

    return json.dumps(
        {
            "kind": signal.kind.value,
            "subjects": list(signal.subjects),
            "callId": signal.call_id,
            "reason": signal.reason},
        separators=(",", ":"))
