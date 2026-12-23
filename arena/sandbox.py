"""Verify agent-proposed patches in a disposable, network-isolated container.

This is a verification gate, not an auto-merge or deployment mechanism.
The sandbox job must run without NVIDIA_API_KEY or a write-capable GitHub token.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_PATCH_BYTES = 40_000
BLOCKED_PATHS = {"arena/selftest.py", "arena/sandbox.py"}


def validate_patch(patch):
    if not isinstance(patch, str) or not patch.strip():
        raise ValueError("No unified diff was supplied.")
    if len(patch.encode("utf-8")) > MAX_PATCH_BYTES or "\\x00" in patch:
        raise ValueError("Patch is empty, oversized, or contains a NUL byte.")

    diff_headers = []
    file_headers = []
    for line in patch.splitlines():
        if line.startswith(("rename from ", "rename to ", "copy from ", "copy to ",
                            "old mode ", "new mode ", "new file mode ", "deleted file mode ")):
            raise ValueError("Renames, copies, and file-mode changes are not accepted.")
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) != 4 or not parts[2].startswith("a/") or not parts[3].startswith("b/"):
                raise ValueError("Patch contains an invalid Git diff header.")
            diff_headers.append((parts[2][2:], parts[3][2:]))
        elif line.startswith("--- ") or line.startswith("+++ "):
            value = line[4:].split("\\t", 1)[0].strip()
            if value == "/dev/null":
                raise ValueError("File creation/deletion is not accepted in this first sandbox stage.")
            prefix = "a/" if line.startswith("--- ") else "b/"
            if not value.startswith(prefix):
                raise ValueError("Patch contains an invalid file path header.")
            file_headers.append(value[2:])

    if not diff_headers or len(file_headers) != 2 * len(diff_headers):
        raise ValueError("Patch must contain paired Git and unified-diff file paths.")
    for index, (old_path, new_path) in enumerate(diff_headers):
        old_header, new_header = file_headers[index * 2:index * 2 + 2]
        if old_path != new_path or old_path != old_header or new_path != new_header:
            raise ValueError("Git and unified-diff paths must match; renames are not accepted.")
        path = Path(old_path)
        if path.is_absolute() or ".." in path.parts or not old_path.startswith("arena/"):
            raise ValueError("Only files under arena/ may be changed.")
        if path.suffix != ".py" or old_path in BLOCKED_PATHS or " " in old_path:
            raise ValueError("Only permitted arena Python source files may be changed.")

    if "GIT binary patch" in patch or "Binary files " in patch:
        raise ValueError("Binary patches are not accepted.")
    return sorted({old_path for old_path, _ in diff_headers})

def _run(command, *, cwd=None, timeout=180, env=None):
    return subprocess.run(
        command, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout, check=False,
    )


def verify_report(report_path):
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    proposals = report.get("code_change_proposals", [])
    if not proposals:
        return {"status": "not_applicable", "reason": "No agent code patch was proposed; no patch was available to sandbox-test."}
    proposal = proposals[0]
    patch = proposal.get("patch", "")
    changed_paths = validate_patch(patch)

    source_root = Path.cwd().resolve()
    with tempfile.TemporaryDirectory(prefix="arena-sandbox-") as temp_name:
        workspace = Path(temp_name) / "workspace"
        shutil.copytree(
            source_root, workspace,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".env", "runs"),
        )
        patch_file = Path(temp_name) / "proposal.patch"
        patch_file.write_text(patch, encoding="utf-8")
        check = _run(["git", "apply", "--check", str(patch_file)], cwd=workspace, timeout=30)
        if check.returncode:
            return {"status": "rejected", "reason": "Patch does not apply cleanly.", "output": check.stdout[-6000:]}
        apply = _run(["git", "apply", str(patch_file)], cwd=workspace, timeout=30)
        if apply.returncode:
            return {"status": "rejected", "reason": "Patch application failed.", "output": apply.stdout[-6000:]}

        safe_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": temp_name}
        pull = _run(["docker", "pull", "python:3.11-slim"], timeout=180, env=safe_env)
        if pull.returncode:
            return {"status": "blocked", "reason": "Could not obtain the pinned Python sandbox image.", "output": pull.stdout[-6000:]}

        command = [
            "docker", "run", "--rm", "--network", "none",
            "--memory", "1g", "--cpus", "1", "--pids-limit", "128",
            "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "--mount", f"type=bind,src={workspace},dst=/workspace,readonly",
            "--workdir", "/workspace", "--user", "65534:65534",
            "--env", "PYTHONDONTWRITEBYTECODE=1",
            "python:3.11-slim", "python", "-c",
            "import ast,pathlib; [compile(p.read_text(encoding='utf-8'),str(p),'exec') for p in pathlib.Path('arena').glob('*.py')]; import arena.selftest; arena.selftest.run_tests()",
        ]
        tested = _run(command, timeout=180, env=safe_env)
        return {
            "status": "passed" if tested.returncode == 0 else "failed",
            "agent": proposal.get("agent", "unknown"),
            "changed_paths": changed_paths,
            "network": "disabled_inside_test_container",
            "secrets_passed_to_container": False,
            "github_write_token_passed": False,
            "test_command": "AST compile + arena.selftest.run_tests()",
            "exit_code": tested.returncode,
            "output": tested.stdout[-10000:],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", help="Mission JSON report or glob pattern")
    args = parser.parse_args()
    matches = sorted(glob.glob(args.report))
    if not matches:
        parser.error("No mission report matched the supplied path.")
    result = verify_report(matches[-1])
    os.makedirs("runs", exist_ok=True)
    Path("runs/sandbox-verification.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] in {"failed", "rejected", "blocked"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
