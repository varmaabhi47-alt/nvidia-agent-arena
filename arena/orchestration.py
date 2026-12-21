"""LangGraph lifecycle wrapper around the existing bounded mission engine."""
from __future__ import annotations
from typing import Any, Callable, TypedDict
from langgraph.graph import END, START, StateGraph

class MissionState(TypedDict, total=False):
    task: str
    client: Any
    models: dict[str, str]
    max_calls: int
    max_tokens: int
    report: dict[str, Any]
    phase: str

def build_mission_graph(executor: Callable[..., dict[str, Any]], checkpointer=None):
    """Create explicit validation, execution, and report-verification phases."""
    def validate_input(state: MissionState) -> dict[str, Any]:
        if not str(state.get("task", "")).strip():
            raise ValueError("Mission task must not be empty.")
        if not state.get("models"):
            raise ValueError("Mission model configuration is missing.")
        return {"phase": "validated"}

    def execute_mission(state: MissionState) -> dict[str, Any]:
        report = executor(state["client"], state["task"], state["models"],
                          state.get("max_calls", 50), state.get("max_tokens", 500))
        return {"report": report, "phase": "executed"}

    def verify_result(state: MissionState) -> dict[str, Any]:
        report = state.get("report") or {}
        if not isinstance(report, dict) or "final_summary" not in report:
            raise RuntimeError("Mission graph received an incomplete engine report.")
        return {"phase": "verified"}

    graph = StateGraph(MissionState)
    graph.add_node("validate_input", validate_input)
    graph.add_node("execute_mission", execute_mission)
    graph.add_node("verify_result", verify_result)
    graph.add_edge(START, "validate_input")
    graph.add_edge("validate_input", "execute_mission")
    graph.add_edge("execute_mission", "verify_result")
    graph.add_edge("verify_result", END)
    return graph.compile(checkpointer=checkpointer)

def execute_with_graph(client, task, models, max_calls=50, max_tokens=500, checkpointer=None):
    """Run a mission through LangGraph without changing engine scheduling."""
    from .engine import execute
    graph = build_mission_graph(execute, checkpointer=checkpointer)
    state = graph.invoke({"client": client, "task": task, "models": models,
                          "max_calls": max_calls, "max_tokens": max_tokens})
    return state["report"]
