from .agents import ROLES

def run_tests():
    assert set(ROLES) == {"researcher", "solver", "skeptic", "verifier"}
    assert len(ROLES) == 4
    assert all(len(prompt) > 20 for prompt in ROLES.values())
    print("PASS: four distinct specialist instructions")
    print("PASS: complete role set")
    print("PASS: offline self-test (no NVIDIA API calls)")
