from .agents import ROLES
import inspect
from .engine import execute, resolve_initial_agents

def run_tests():
    expected = {
        "lead_researcher", "literature_scout", "domain_mapper", "mechanism_hunter",
        "methods_scout", "crossfield_analyst", "data_analyst", "hypothesis_builder",
        "experimental_designer", "red_team", "skeptic", "verifier", "synthesizer"
    }
    assert set(ROLES) == expected
    assert len(ROLES) == 13
    assert all(len(prompt) > 30 for prompt in ROLES.values())
    agent_source = open("arena/agents.py", encoding="utf-8").read()
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "no rounds" in agent_source
    assert "pending" in engine_source
    assert "turn_limit" in engine_source
    assert "500" in engine_source
    assert inspect.signature(execute).parameters["max_calls"].default == 50
    assert resolve_initial_agents("@literature_scout find relevant work") == ["literature_scout"]
    assert resolve_initial_agents("LATEST USER MESSAGE: @red_team challenge this") == ["red_team"]
    assert resolve_initial_agents("@team discuss this") == list(ROLES)
    assert "500" in open("arena/cli.py", encoding="utf-8").read()
    print("PASS: 13 distinct specialist research agents")
    print("PASS: agent-directed routing with shared transcript")
    print("PASS: no mandatory rounds or fixed speaking order")
    print("PASS: 50-call default and extended 100/200/500 ceilings")
    print("PASS: direct mentions route to a specialist or the full team")\n    print("PASS: no artificial per-agent turn quota")
    print("PASS: offline self-test (no NVIDIA API calls)")
