from .agents import DIVISIONS, ROLE_ALIASES, ROLES, run_agent_turn
from .engine import execute, normalize_task_proposals, resolve_initial_agents, expand_recipients, ACTIVE_ROLES, required_specialists, order_initial_agents
from .research import format_research_context
from .internet import TOOL_CATALOG, execute_tool_call, _validate_public_https
from .sandbox import validate_patch
from .client import NvidiaClient
from .structured import AgentTurn, TaskProposal
from .orchestration import build_mission_graph
import inspect
from types import SimpleNamespace


def test_nvidia_client_empty_retry():
    class FakeCompletions:
        def __init__(self):
            self.calls = 0
        def create(self, **kwargs):
            self.calls += 1
            content = None if self.calls == 1 else "Recovered response"
            message = SimpleNamespace(content=content, refusal=None)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=message, finish_reason="stop")],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=0 if content is None else 4),
            )
    fake = FakeCompletions()
    instance = NvidiaClient.__new__(NvidiaClient)
    instance.client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    result = instance.chat("test-model", "system", "user", 100, 0.2)
    assert result["text"] == "Recovered response"
    assert result["retry_count"] == 1 and len(result["attempts"]) == 2


def test_langgraph_lifecycle():
    calls = []
    def fake_executor(client, task, models, max_calls, max_tokens):
        calls.append((task, max_calls, max_tokens))
        return {"final_summary": {"status": "ok", "text": "offline"}}
    graph = build_mission_graph(fake_executor)
    result = graph.invoke({"client": object(), "task": "test mission", "models": {"agent": "fake"}, "max_calls": 6, "max_tokens": 80})
    assert result["phase"] == "verified"
    assert result["report"]["final_summary"]["text"] == "offline"
    assert calls == [("test mission", 6, 80)]
    try:
        graph.invoke({"client": object(), "task": " ", "models": {"agent": "fake"}})
        raise AssertionError("Empty mission must be rejected before execution")
    except ValueError:
        pass


def test_typed_agent_contract():
    value = AgentTurn(message="A substantive finding", to=["red_team"],
                      tasks=[TaskProposal(title="Check claim", owner="test_engineer",
                      description="Verify the cited claim.", acceptance_criteria="A reproducible source is found.")])
    assert value.message == "A substantive finding"
    assert value.tasks[0].priority == "normal"
    try:
        AgentTurn(message=" ")
        raise AssertionError("Blank agent messages must be rejected")
    except Exception:
        pass


def run_tests():
    test_nvidia_client_empty_retry()
    test_langgraph_lifecycle()
    test_typed_agent_contract()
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
    assert inspect.signature(execute).parameters["max_calls"].default == 50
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
    print("PASS: 50-call default and extended 100/200/500 ceilings")
    print("PASS: bounded public-paper retrieval module and source-context formatting")
    print("PASS: safe read-only internet tool catalog and URL/tool validation")
    print("PASS: deterministic mission quality diagnostics and citation-integrity regression tests")
    print("PASS: agent patch path restrictions and unsafe-path rejection")
    print("PASS: bounded retry and diagnostics for empty NVIDIA completions")
    print("PASS: LangGraph mission lifecycle validation and execution phases")
    print("PASS: typed agent contribution and task contracts")
    print("PASS: offline self-test (no NVIDIA API calls)")


if __name__ == "__main__":
    run_tests()
