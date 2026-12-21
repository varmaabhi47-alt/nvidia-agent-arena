from concurrent.futures import ThreadPoolExecutor, as_completed

ROLES = {
    "researcher": "You are the Research Agent. Break the task into key facts, relevant concepts and a structured approach. Label assumptions.",
    "solver": "You are the Solution Agent. Produce a concrete, practical solution. Explain steps and trade-offs.",
    "skeptic": "You are the Adversarial Agent. Find hidden assumptions, failure modes, counterexamples and flaws in the task framing.",
    "verifier": "You are the Verification Agent. Define evidence requirements and tests that could falsify a proposed answer. Never claim tests were run unless evidence is provided.",
}

def run_specialists(client, task, models, max_tokens):
    missing = [role for role in ROLES if not models.get(role)]
    if missing:
        raise ValueError("Missing model IDs for: " + ", ".join(missing))
    results = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(client.chat, models[role], ROLES[role], "TASK:\n" + task, max_tokens, 0.25): role
            for role in ROLES
        }
        for future in as_completed(futures):
            role = futures[future]
            try:
                results[role] = {"status": "ok", **future.result()}
            except Exception as exc:
                results[role] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    return results

def run_critic(client, task, drafts, model, max_tokens):
    packed = "\n\n".join(
        f"### {role.upper()} ({item.get('status')})\n{item.get('text', item.get('error', ''))}"
        for role, item in drafts.items()
    )
    return client.chat(
        model,
        "You are the Critic Agent. Identify disagreements, unsupported claims, omissions and the three most important checks. Be fair and precise.",
        f"TASK:\n{task}\n\nAGENT DRAFTS:\n{packed}",
        max_tokens, 0.15,
    )

def run_judge(client, task, drafts, critique, model, max_tokens):
    packed = "\n\n".join(
        f"### {role.upper()}\n{item.get('text', item.get('error', 'No response'))}"
        for role, item in drafts.items()
    )
    return client.chat(
        model,
        "You are the Coordinator/Judge Agent. Synthesize supported points, resolve disagreements transparently and do not invent evidence. End with confidence (low/medium/high) and unresolved questions.",
        f"TASK:\n{task}\n\nSPECIALIST OUTPUTS:\n{packed}\n\nCRITIC REVIEW:\n{critique.get('text', 'Critic failed')}",
        max_tokens, 0.15,
    )
