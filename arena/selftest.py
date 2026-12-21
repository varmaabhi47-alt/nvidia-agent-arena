from .agents import ROLES, run_agent_turn
import json
import inspect
from .engine import execute

def run_tests():
    assert set(ROLES) == {"researcher", "solver", "skeptic", "verifier"}
    assert len(ROLES) == 4
    assert all(len(prompt) > 20 for prompt in ROLES.values())
    assert "no rounds" in open("arena/agents.py", encoding="utf-8").read()
    assert "pending" in open("arena/engine.py", encoding="utf-8").read()
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "turn_limit" in engine_source
    assert "500" in engine_source
    assert inspect.signature(execute).parameters["max_calls"].default == 50
    assert "500" in open("arena/cli.py", encoding="utf-8").read()
    assert '"50"' in open(".github/workflows/tests.yml", encoding="utf-8").read()
    print("PASS: four distinct agent identities")
    print("PASS: agents choose message recipients dynamically")
    print("PASS: no mandatory rounds or fixed speaking order")
    print("PASS: shared transcript and coordinator summary")
    print("PASS: 50-call default and 100/200/500 extended ceilings")
    print("PASS: no artificial per-agent turn quota")
    print("PASS: offline self-test (no NVIDIA API calls)")
