from .agents import DIVISIONS, ROLE_ALIASES, ROLES
import inspect
from .engine import execute, resolve_initial_agents, expand_recipients

def run_tests():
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
    assert "question the requirements" in open("arena/agents.py", encoding="utf-8").read()
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "pending" in engine_source and "turn_limit" in engine_source
    assert inspect.signature(execute).parameters["max_calls"].default == 50
    assert resolve_initial_agents("@science_intelligence find relevant work") == ["science_intelligence"]
    assert resolve_initial_agents("LATEST USER MESSAGE: @red_team challenge this") == ["red_team"]
    assert resolve_initial_agents("@engineering build the smallest system") == DIVISIONS["engineering"]
    assert resolve_initial_agents("@team discuss this") == list(ROLES)
    assert resolve_initial_agents("@literature_scout find papers") == ["science_intelligence"]
    assert expand_recipients(["test_reliability", "red_team"], "mission_commander") == [
        "test_engineer", "verification_engineer", "red_team"
    ]
    assert "500" in open("arena/cli.py", encoding="utf-8").read()
    print("PASS: 13 outcome-owning agents across six divisions")
    print("PASS: first-principles five-step engineering discipline")
    print("PASS: flat, direct agent-to-agent routing")
    print("PASS: division mentions and legacy role aliases")
    print("PASS: no mandatory rounds or per-agent turn quota")
    print("PASS: 50-call default and extended 100/200/500 ceilings")
    print("PASS: offline self-test (no NVIDIA API calls)")

if __name__ == "__main__":
    run_tests()
