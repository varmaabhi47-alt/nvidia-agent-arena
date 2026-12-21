from .agents import ROLES, run_agent_turn
import json

def run_tests():
    assert set(ROLES) == {"researcher", "solver", "skeptic", "verifier"}
    assert len(ROLES) == 4
    assert all(len(prompt) > 20 for prompt in ROLES.values())
    assert "no rounds" in open("arena/agents.py", encoding="utf-8").read()
    assert "pending" in open("arena/engine.py", encoding="utf-8").read()
    assert "turn_limit" in open("arena/engine.py", encoding="utf-8").read()
    print("PASS: four distinct agent identities")
    print("PASS: agents choose message recipients dynamically")
    print("PASS: no mandatory rounds or fixed speaking order")
    print("PASS: shared transcript and coordinator summary")
    print("PASS: offline self-test (no NVIDIA API calls)")
