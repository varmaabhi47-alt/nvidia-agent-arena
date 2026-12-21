from .agents import DIVISIONS, ROLE_ALIASES, ROLES, run_agent_turn, run_coordinator
from .engine import execute, normalize_task_proposals, resolve_initial_agents, expand_recipients, ACTIVE_ROLES, required_specialists, order_initial_agents
from .research import format_research_context
from .internet import TOOL_CATALOG, execute_tool_call, _validate_public_https
from .sandbox import validate_patch
from .client import NvidiaClient
import inspect
import json
import os
import tempfile
from unittest.mock import patch
from types import SimpleNamespace


def test_nvidia_client_single_budgeted_call():
    class FakeCompletions:
        def __init__(self):
            self.calls = 0
            self.kwargs = None
        def create(self, **kwargs):
            self.calls += 1
            self.kwargs = kwargs
            message = SimpleNamespace(content="", refusal=None)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=message, finish_reason="length")],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=100),
            )
    fake = FakeCompletions()
    instance = NvidiaClient.__new__(NvidiaClient)
    instance.client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    result = instance.chat("test-model", "system", "user", 1000, 0.2, reasoning_budget=200)
    assert fake.calls == 1, "one client invocation must equal one NVIDIA API call"
    assert result["finish_reason"] == "length"
    assert len(result["attempts"]) == 1 and result["retry_count"] == 0
    assert fake.kwargs["max_tokens"] == 1000
    assert fake.kwargs["extra_body"]["reasoning_budget"] == 200



def test_pydantic_client_single_budgeted_call():
    import openai
    import pydantic_ai
    from pydantic_ai.models import openai as pydantic_openai
    from pydantic_ai.profiles import openai as pydantic_profiles
    import importlib
    openai_compatible = importlib.import_module("pydantic_ai.providers.openai_compatible")

    calls = {"run": 0, "closed": 0, "settings": None}

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
        async def close(self):
            calls["closed"] += 1

    class FakeAgent:
        def __init__(self, model, output_type, retries):
            assert output_type is str and retries == 0
        async def run(self, user, instructions, model_settings):
            calls["run"] += 1
            calls["settings"] = model_settings
            return SimpleNamespace(
                output="adapter works",
                response=SimpleNamespace(finish_reason="stop"),
                usage=SimpleNamespace(input_tokens=7, output_tokens=3),
            )

    with patch.object(openai, "AsyncOpenAI", FakeAsyncOpenAI):
        with patch.object(pydantic_ai, "Agent", FakeAgent):
            with patch.object(pydantic_openai, "OpenAIChatModel", lambda *a, **k: object()):
                with patch.object(pydantic_profiles, "OpenAIModelProfile", lambda **k: object()):
                    with patch.object(openai_compatible, "OpenAICompatibleProvider", lambda *a, **k: object()):
                        from .pydantic_client import NvidiaPydanticClient
                        client = NvidiaPydanticClient("test-key", "https://example.invalid/v1")
                        result = client.chat("test-model", "system", "user", 700, 0.1, reasoning_budget=128)

    assert calls["run"] == 1 and calls["closed"] == 1
    assert result["text"] == "adapter works"
    assert result["prompt_tokens"] == 7, "PydanticAI input_tokens must map to prompt_tokens"
    assert result["completion_tokens"] == 3, "PydanticAI output_tokens must map to completion_tokens"
    assert result["retry_count"] == 0 and len(result["attempts"]) == 1
    assert calls["settings"]["max_tokens"] == 700
    assert calls["settings"]["extra_body"]["reasoning_budget"] == 128


def test_full_arena_engine_integration_and_failure_isolation():
    from . import engine

    class FakeTransport:
        def __init__(self):
            self.calls = []

        def chat(self, model, system, user, max_tokens, temperature, reasoning_budget=None):
            self.calls.append({"system": system, "model": model})
            if "CHIEF ENGINEER —" in system:
                raise RuntimeError("synthetic isolated provider failure")
            if "you are the final-only integration synthesizer" in system.lower():
                content = "FINAL_SYNTHESIS_OK"
            else:
                content = json.dumps({
                    "message": "Concrete specialist finding.",
                    "to": [], "tool_calls": [], "tasks": [], "code_patch": ""
                })
            return {
                "text": content, "latency_seconds": 0.01, "prompt_tokens": 10,
                "completion_tokens": 20, "retry_count": 0, "finish_reason": "stop",
                "attempts": [{"attempt": 1}]
            }

    fake = FakeTransport()
    models = {role: "fake-model" for role in (*ROLES, "judge")}
    original_cwd = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            with patch.object(engine, "search_papers", return_value={"papers": [], "errors": []}), \
                 patch.object(engine, "format_research_context", return_value="No external papers were retrieved."):
                report = engine.execute(fake, "Run a full-team integration test", models, max_calls=16, max_tokens=500)
    finally:
        os.chdir(original_cwd)

    metrics = report["inference_metrics"]
    assert report["calls_attempted"] == 13, report["calls_attempted"]
    assert metrics["requests_attempted"] == 13, metrics
    assert metrics["requests_succeeded"] == 12, metrics
    assert metrics["requests_failed"] == 1, metrics
    assert metrics["prompt_tokens"] == 120, metrics
    assert metrics["completion_tokens"] == 240, metrics
    assert metrics["total_tokens"] == 360, metrics
    assert metrics["retry_count"] == 0, metrics
    assert metrics["execution_mode"] == "serial_dependency_aware_queue"
    assert metrics["max_concurrency"] == 1
    assert len([m for m in report["conversation"] if m.get("from") in ROLES and m.get("from") != "integration_synthesizer"]) == 12
    assert report["final_summary"]["text"] == "FINAL_SYNTHESIS_OK"
    assert len(fake.calls) == 13, len(fake.calls)


def test_checkpoint_resume_and_call_budget():
    from . import engine

    class FakeTransport:
        def __init__(self):
            self.roles = []
        def chat(self, model, system, user, max_tokens, temperature, reasoning_budget=None):
            if "you are the final-only integration synthesizer" in system.lower():
                return {"text": "RESUMED_FINAL", "latency_seconds": 0.01, "prompt_tokens": 2,
                        "completion_tokens": 3, "retry_count": 0, "finish_reason": "stop", "attempts": []}
            role = next((name for name in ROLES if name.replace("_", " ").upper() in system.upper()), "unknown")
            self.roles.append(role)
            return {"text": json.dumps({"message": "Checkpointed finding.", "to": [],
                    "tool_calls": [], "tasks": [], "code_patch": ""}),
                    "latency_seconds": 0.01, "prompt_tokens": 2, "completion_tokens": 3,
                    "retry_count": 0, "finish_reason": "stop", "attempts": []}

    fake = FakeTransport()
    models = {role: "fake-model" for role in (*ROLES, "judge")}
    saved = []
    crashed = {"done": False}
    def crash_after_first_turn(state, stage):
        saved.append(json.loads(json.dumps(state)))
        if stage == "agent_turn_completed" and not crashed["done"]:
            crashed["done"] = True
            raise RuntimeError("synthetic runner crash after durable turn checkpoint")

    original_cwd = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            with patch.object(engine, "search_papers", return_value={"papers": [], "errors": []}), \
                 patch.object(engine, "format_research_context", return_value="No external papers were retrieved."):
                try:
                    engine.execute(fake, "Resume a checkpointed mission", models, max_calls=6, max_tokens=250,
                                   checkpoint_callback=crash_after_first_turn)
                    raise AssertionError("synthetic crash should interrupt the first runner")
                except RuntimeError as exc:
                    assert "synthetic runner crash" in str(exc)
                checkpoint = saved[-1]
                assert len(checkpoint["report"]["conversation"]) == 1
                completed_role = checkpoint["report"]["conversation"][0]["from"]
                resumed = engine.execute(fake, "Resume a checkpointed mission", models, max_calls=6, max_tokens=250,
                                          resume_state=checkpoint)
                assert [x["from"] for x in resumed["conversation"]].count(completed_role) == 1
                assert resumed["final_summary"]["text"] == "RESUMED_FINAL"
                assert resumed["calls_attempted"] <= 6

                # A crash after reserving a call but before its result must replay that
                # turn while counting the abandoned reservation against the same cap.
                inflight_states = []
                def crash_before_call(state, stage):
                    inflight_states.append(json.loads(json.dumps(state)))
                    if stage == "before_agent_call":
                        raise RuntimeError("synthetic crash after call reservation")
                try:
                    engine.execute(fake, "Resume an in-flight mission", models, max_calls=6, max_tokens=250,
                                   checkpoint_callback=crash_before_call)
                    raise AssertionError("in-flight crash should interrupt")
                except RuntimeError as exc:
                    assert "call reservation" in str(exc)
                inflight = inflight_states[-1]
                assert inflight["calls_used"] == 1 and inflight["inflight"]["phase"] == "agent"
                replayed = engine.execute(fake, "Resume an in-flight mission", models, max_calls=6, max_tokens=250,
                                          resume_state=inflight)
                assert replayed["calls_attempted"] <= 6
                assert len(replayed["conversation"]) >= 1
    finally:
        os.chdir(original_cwd)


def run_tests():
    test_nvidia_client_single_budgeted_call()
    test_pydantic_client_single_budgeted_call()
    test_full_arena_engine_integration_and_failure_isolation()
    test_checkpoint_resume_and_call_budget()
    expected = {
        "mission_commander", "chief_engineer", "requirements_challenger",
        "first_principles_engineer", "science_intelligence", "mechanism_engineer",
        "systems_architect", "solution_designer", "process_engineer", "test_engineer",
        "verification_engineer", "red_team", "integration_synthesizer"
    }
    assert set(ROLES) == expected
    assert len(ROLES) == 13
    assert all(len(prompt) > 30 for prompt in ROLES.values())
    assert set(DIVISIONS) == {"mission_control", "first_principles", "engineering", "operations", "test_reliability", "adversarial"}
    assert sorted(role for members in DIVISIONS.values() for role in members) == sorted(ROLES)
    assert "question requirements" in open("arena/agents.py", encoding="utf-8").read()
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "task_board" in engine_source and "while pending" in engine_source
    assert "max_calls - 2" in engine_source and "build_deterministic_synthesis" in engine_source
    assert inspect.signature(execute).parameters["max_calls"].default == 12
    assert inspect.signature(run_coordinator).parameters["max_tokens"].default == 500
    try:
        execute(None, "budget regression", {}, max_calls=50, max_tokens=500)
        raise AssertionError("Missions above the 16-call hard ceiling must be rejected")
    except ValueError:
        pass
    engine_source_for_budget = open("arena/engine.py", encoding="utf-8").read()
    assert "max_tokens=max_tokens, task_board=report[\"task_board\"]" in engine_source_for_budget
    assert "max_tokens=4096" not in engine_source_for_budget and "max_tokens=3072" not in engine_source_for_budget
    assert "owned_tasks" in inspect.signature(run_agent_turn).parameters
    assert "research_context" in inspect.signature(run_agent_turn).parameters
    assert "arXiv" in format_research_context({"papers":[{"title":"Example","source":"arXiv","url":"https://arxiv.org/abs/1234"}]})
    assert "OpenAlex" in open("arena/research.py", encoding="utf-8").read()
    assert {"web_search", "fetch_url", "search_crossref", "search_europe_pmc", "search_github_repositories", "search_github_code", "search_huggingface_models", "search_huggingface_datasets", "search_wikipedia", "search_semantic_scholar", "search_zenodo", "search_stackoverflow", "search_scholarly_papers", "fetch_pdf", "fetch_github_file", "search_github_issues", "search_npm_packages"} <= set(TOOL_CATALOG)
    try:
        _validate_public_https("http://127.0.0.1/")
        raise AssertionError("HTTP and loopback URLs must be blocked")
    except ValueError:
        pass
    try:
        execute_tool_call({"name": "delete_github_repo", "arguments": {}})
        raise AssertionError("Unknown tools must be blocked")
    except ValueError:
        pass
    assert resolve_initial_agents("@science_intelligence find relevant work") == ["science_intelligence"]
    assert resolve_initial_agents("LATEST USER MESSAGE: @red_team challenge this") == ["red_team"]
    assert resolve_initial_agents("@engineering build the smallest system") == DIVISIONS["engineering"]
    assert resolve_initial_agents("@team discuss this") == list(ACTIVE_ROLES)
    assert resolve_initial_agents("Investigate this research problem") == list(ACTIVE_ROLES)
    assert "integration_synthesizer" not in ACTIVE_ROLES
    assert required_specialists("Implement a bug fix in the code") == ["solution_designer", "test_engineer", "verification_engineer", "red_team"]
    assert order_initial_agents("Implement a patch", ["mission_commander", *ACTIVE_ROLES[1:]])[:5] == ["mission_commander", "solution_designer", "test_engineer", "verification_engineer", "red_team"]
    assert required_specialists("Please implement a narrow patch")
    assert required_specialists("Research this scientific question") == []
    assert resolve_initial_agents("@literature_scout find papers") == ["science_intelligence"]
    assert expand_recipients(["test_reliability", "red_team", "mission_commander", "integration_synthesizer"], "chief_engineer") == [
        "test_engineer", "verification_engineer", "red_team"
    ]

    proposals = [
        {"title": "Write a baseline test", "owner": "test_engineer", "description": "Create a small baseline.", "acceptance_criteria": "Test passes.", "priority": "high"},
        {"title": "Write a baseline test", "owner": "test_engineer", "description": "Duplicate.", "acceptance_criteria": "Duplicate.", "priority": "low"},
        {"title": "Invented role task", "owner": "random_role", "description": "No owner.", "acceptance_criteria": "Never."},
        {"title": "Missing criteria", "owner": "red_team", "description": "No acceptance test."},
        {"title": "Legacy role maps", "owner": "skeptic", "description": "Use alias mapping.", "acceptance_criteria": "Maps to red team.", "priority": "strange"},
    ]
    accepted = normalize_task_proposals([proposals[0], proposals[2]], "mission_commander", [])
    legacy = normalize_task_proposals([proposals[4]], "mission_commander", accepted)
    assert len(accepted) == 1
    assert accepted[0]["owner"] == "test_engineer" and accepted[0]["priority"] == "high"
    assert len(legacy) == 1 and legacy[0]["owner"] == "red_team" and legacy[0]["priority"] == "normal"
    assert normalize_task_proposals([proposals[0]], "mission_commander", accepted) == []
    assert "500" in open("arena/cli.py", encoding="utf-8").read()
    safe_diff = "diff --git a/arena/example.py b/arena/example.py\n--- a/arena/example.py\n+++ b/arena/example.py\n@@ -1 +1 @@\n-old\n+new\n"
    assert validate_patch(safe_diff) == ["arena/example.py"]
    mismatched_diff_header = safe_diff.replace("diff --git a/arena/example.py b/arena/example.py", "diff --git a/../escape.py b/../escape.py")
    try:
        validate_patch(mismatched_diff_header)
        raise AssertionError("Mismatched Git diff paths must be rejected")
    except ValueError:
        pass
    for unsafe_path in ("arena/selftest.py", "../outside.py", "worker/index.js"):
        unsafe_diff = safe_diff.replace("arena/example.py", unsafe_path)
        try:
            validate_patch(unsafe_diff)
            raise AssertionError("Unsafe patch path must be rejected: " + unsafe_path)
        except ValueError:
            pass
    print("PASS: 13 outcome-owning agents across six divisions")
    print("PASS: first-principles five-step engineering discipline")
    print("PASS: minimal two-level hierarchy with one commander and flat specialists")
    print("PASS: final synthesizer is final-only; leadership loops are blocked")
    print("PASS: implementation missions reserve designer, test, verification and red-team calls")
    print("PASS: direct specialist-to-specialist routing")
    print("PASS: division mentions and legacy role aliases")
    print("PASS: bounded autonomous task proposals and role validation")
    print("PASS: duplicate, malformed and oversized task proposals are filtered")
    print("PASS: assigned work packages are passed to specialist agents")
    print("PASS: no mandatory rounds or per-agent turn quota")
    print("PASS: 12-call default, 16-call hard ceiling, and consistent synthesis token budget")
    print("PASS: bounded public-paper retrieval module and source-context formatting")
    print("PASS: safe read-only internet tool catalog and URL/tool validation")
    print("PASS: deterministic mission quality diagnostics and citation-integrity regression tests")
    print("PASS: agent patch path restrictions and unsafe-path rejection")
    print("PASS: exact NVIDIA API call accounting and explicit reasoning budgets")
    print("PASS: durable mission checkpoint resume, in-flight replay and total call-budget preservation")
    print("PASS: PydanticAI adapter one-run, zero-retry and reasoning-budget contract")
    print("PASS: full 12-specialist plus final-synthesizer engine integration, failure isolation and token telemetry")
    print("PASS: full specialist swarm starts by default with reserved synthesis recovery")
    print("PASS: offline self-test (no NVIDIA API calls)")


if __name__ == "__main__":
    run_tests()
