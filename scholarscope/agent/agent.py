"""Run the tool-calling Gemini research assistant."""

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from google.genai import types

from core.llm import generate_with_tools
from .prompts import build_system_prompt
from .tools import AgentContext, build_tools, get_tool_declarations


_MAX_TOOL_STEPS = 6
_SUGGESTIONS_RE = re.compile(r"(?im)^SUGGESTIONS:\s*(.*)$")
_SOURCE_RE = re.compile(r"\[S\d+\]")


@dataclass
class AgentResult:
    """Answer and evidence produced by one research-agent turn."""

    answer: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    structured: dict[str, Any] | None = None


def _read(item: Any, key: str, default: Any = None) -> Any:
    """Read a field from an SDK object or a persisted message dictionary."""
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _content_history(history: list[Any]) -> list[types.Content]:
    """Convert persisted messages to Gemini roles and retain recent turns."""
    contents: list[types.Content] = []
    for message in history[-10:]:
        if isinstance(message, types.Content):
            contents.append(message)
            continue
        role = str(_read(message, "role", ""))
        text = str(_read(message, "content", "") or "")
        if role in {"assistant", "model"}:
            role = "model"
        elif role != "user":
            continue
        if text:
            contents.append(
                types.Content(role=role, parts=[types.Part(text=text)])
            )
    return contents


def _summary_args(arguments: dict[str, Any]) -> dict[str, Any]:
    """Keep the tool trace concise and omit large prompt contents."""
    summary: dict[str, Any] = {}
    for key, value in arguments.items():
        if key in {"query", "hypothesis"} and isinstance(value, str):
            summary[key] = value[:120]
        elif isinstance(value, list):
            summary[key] = value[:6]
        elif isinstance(value, (str, int, float, bool)) or value is None:
            summary[key] = value
    return summary


def _tool_error_message(error: Exception) -> str:
    """Map provider failures to a safe, actionable user-facing message."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    detail = str(error).lower()
    if str(status) == "429" or "resource_exhausted" in detail or "429" in detail:
        return (
            "Gemini is rate-limiting requests right now. Please wait a moment "
            "and try again."
        )
    if str(status) == "503" or "503" in detail:
        return "Gemini is temporarily unavailable. Please try again shortly."
    return "The research agent could not complete this request. Please try again."


def _is_provider_limit(error: Exception) -> bool:
    """Identify rate-limit and temporary-unavailable errors from Gemini."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    detail = str(error).lower()
    return (
        str(status) in {"429", "503"}
        or "resource_exhausted" in detail
        or "429" in detail
        or "503" in detail
    )


def _split_suggestions(answer: str) -> tuple[str, list[str]]:
    """Remove the required suggestions line and return its short questions."""
    match = _SUGGESTIONS_RE.search(answer)
    if match is None:
        return answer.strip(), []
    suggestions = [
        item.strip()
        for item in match.group(1).split("|")
        if item.strip()
    ][:3]
    answer = _SUGGESTIONS_RE.sub("", answer).strip()
    return answer, suggestions


def _structured_refs(value: Any, key: str = "") -> set[str]:
    """Collect source IDs represented in structured tool output."""
    refs: set[str] = set()
    if isinstance(value, dict):
        for child_key, child in value.items():
            refs.update(_structured_refs(child, str(child_key)))
    elif isinstance(value, list):
        for child in value:
            refs.update(_structured_refs(child, key))
    elif isinstance(value, str):
        if key == "ref" and re.fullmatch(r"S\d+", value):
            refs.add(f"[{value}]")
        refs.update(_SOURCE_RE.findall(value))
    return refs


def _response_content(response: Any) -> types.Content | None:
    """Return the first model content exactly as supplied by the SDK."""
    candidates = _read(response, "candidates", []) or []
    if not candidates:
        return None
    return _read(candidates[0], "content")


def run_agent(
    ctx: AgentContext,
    history: list[Any],
    user_message: str,
    on_step: Callable[[str], None] | None = None,
) -> AgentResult:
    """Run a bounded manual Gemini function-calling loop for one chat turn."""
    tool_functions = build_tools(ctx)
    config = types.GenerateContentConfig(
        system_instruction=build_system_prompt(
            ctx.papers,
            ctx.workspace_summaries,
        ),
        tools=[types.Tool(function_declarations=get_tool_declarations())],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(
            disable=True
        ),
    )
    contents = _content_history(history)
    contents.append(
        types.Content(role="user", parts=[types.Part(text=user_message)])
    )
    tool_trace: list[dict[str, Any]] = []
    structured: dict[str, Any] | None = None
    final_answer = ""
    tool_calls = 0

    try:
        for _ in range(_MAX_TOOL_STEPS):
            response = generate_with_tools(contents, config)
            model_content = _response_content(response)
            if model_content is None:
                final_answer = (
                    "The research agent returned an empty response. Please try again."
                )
                break

            # Keep the original SDK content object; it may contain a thought signature.
            contents.append(model_content)
            parts = _read(model_content, "parts", []) or []
            calls = [
                _read(part, "function_call")
                for part in parts
                if _read(part, "function_call") is not None
            ]
            if not calls:
                final_answer = str(_read(response, "text", "") or "")
                break

            function_responses: list[types.Part] = []
            for call in calls:
                name = str(_read(call, "name", "") or "")
                raw_arguments = _read(call, "args", {}) or {}
                arguments = (
                    dict(raw_arguments) if isinstance(raw_arguments, dict) else {}
                )
                if on_step is not None:
                    on_step(
                        {
                            "retrieve_passages": "Searching your papers...",
                            "compare_papers": "Comparing papers...",
                            "evaluate_hypothesis": "Testing your theory...",
                        }.get(name, "Reading your research workspace...")
                    )

                if tool_calls >= _MAX_TOOL_STEPS:
                    result: Any = "The agent reached its tool-call limit for this turn."
                else:
                    try:
                        function = tool_functions.get(name)
                        if function is None:
                            result = "This tool is not available."
                        else:
                            result = function(**arguments)
                        if (
                            name in {"compare_papers", "evaluate_hypothesis"}
                            and isinstance(result, dict)
                        ):
                            structured = result
                    except Exception as error:
                        if _is_provider_limit(error):
                            return AgentResult(
                                answer=_tool_error_message(error),
                                tool_trace=tool_trace,
                                structured=structured,
                            )
                        result = "This research operation could not be completed."
                    tool_calls += 1

                tool_trace.append(
                    {"tool": name or "unknown", "args": _summary_args(arguments)}
                )
                function_responses.append(
                    types.Part.from_function_response(
                        name=name or "unknown",
                        response={"result": result},
                    )
                )

            contents.append(types.Content(role="user", parts=function_responses))
        else:
            final_answer = (
                "I reached the research step limit before completing an answer. "
                "Please narrow the question or select fewer papers."
            )
    except Exception as error:
        return AgentResult(
            answer=_tool_error_message(error),
            tool_trace=tool_trace,
            structured=structured,
        )

    answer, suggestions = _split_suggestions(final_answer)
    if not suggestions:
        suggestions = [
            "What evidence supports this?",
            "Which limitations matter most?",
            "Can we compare another paper?",
        ]
    cited_refs = set(_SOURCE_RE.findall(answer))
    if structured is not None:
        cited_refs.update(_structured_refs(structured))
    sources = [
        source
        for ref, source in ctx.sources.items()
        if f"[{ref}]" in cited_refs
    ]
    return AgentResult(
        answer=answer,
        sources=sources,
        tool_trace=tool_trace,
        suggestions=suggestions,
        structured=structured,
    )
