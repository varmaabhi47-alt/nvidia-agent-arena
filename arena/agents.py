from concurrent.futures import ThreadPoolExecutor, as_completed

ROLES = {
    "researcher": "You are the Research Agent. Break the task into key facts, relevant concepts and a structured approach. Label assumptions.",
    "solver": "You are the Solution Agent. Produce a concrete, practical solution. Explain steps and trade-offs.",
    "skeptic": "You are the Adversarial Agent. Find hidden assumptions, failure modes, counterexamples and flaws in the task framing.",
    "verifier": "You are the Verification Agent. Define evidence requirements and tests that could falsify a proposed answer. Never claim tests were run unless evidence is provided.",
}

def _parallel_calls(client, jobs):
    results = {}
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = {pool.submit(client.chat, *args): key for key, args in jobs.items()}
        for future in as_completed(futures):
            key = futures[future]
            try:
                results[key] = {"status": "ok", **future.result()}
            except Exception as exc:
                results[key] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    return results

def run_specialists(client, task, models, max_tokens):
    missing = [role for role in ROLES if not models.get(role)]
    if missing:
        raise ValueError("Missing model IDs for: " + ", ".join(missing))
    jobs = {
        role: (models[role], ROLES[role], "TASK:\\n" + task, max_tokens, 0.25)
        for role in ROLES
    }
    return _parallel_calls(client, jobs)

def run_discussion(client, task, drafts, models, max_tokens):
    """Each specialist reads all first-round replies and sends a second-round response."""
    jobs = {}
    for role, own_prompt in ROLES.items():
        peers = "\\n\\n".join(
            f"### {peer.upper()} ({item.get('status')})\\n{item.get('text', item.get('error', 'No response'))}"
            for peer, item in drafts.items() if peer != role
        )
        system = (
            own_prompt + "\\n\\nYou are now in the team's discussion round. "
            "Engage directly with your peers: name at least one agent you agree or disagree with, "
            "quote or precisely identify the claim, explain why, revise your own view if warranted, "
            "and state what evidence would settle remaining disagreement. Do not pretend the agents "
            "spoke outside the messages provided."
        )
        user = (
            f"TASK:\\n{task}\\n\\nYOUR FIRST-ROUND POSITION:\\n"
            f"{drafts.get(role, {}).get('text', 'Your first round failed.')}\\n\\n"
            f"MESSAGES FROM YOUR PEERS:\\n{peers}\\n\\n"
            "Write your second-round reply to the team. Be specific and candid."
        )
        jobs[role] = (models[role], system, user, max_tokens, 0.2)
    return _parallel_calls(client, jobs)

def run_critic(client, task, drafts, discussion, model, max_tokens):
    packed = "\\n\\n".join(
        f"### {role.upper()} FIRST ROUND ({item.get('status')})\\n{item.get('text', item.get('error', ''))}"
        for role, item in drafts.items()
    )
    replies = "\\n\\n".join(
        f"### {role.upper()} REPLY ({item.get('status')})\\n{item.get('text', item.get('error', ''))}"
        for role, item in discussion.items()
    )
    return client.chat(
        model,
        "You are the Critic Agent. Audit both rounds. Identify disagreements, unsupported claims, omissions, whether agents genuinely engaged with peers, and the three most important checks. Be fair and precise.",
        f"TASK:\\n{task}\\n\\nFIRST-ROUND DRAFTS:\\n{packed}\\n\\nTEAM DISCUSSION:\\n{replies}",
        max_tokens, 0.15,
    )

def run_judge(client, task, drafts, discussion, critique, model, max_tokens):
    def pack(stage):
        return "\\n\\n".join(
            f"### {role.upper()}\\n{item.get('text', item.get('error', 'No response'))}"
            for role, item in stage.items()
        )
    return client.chat(
        model,
        "You are the Coordinator/Judge Agent. Synthesize supported points, resolve disagreements transparently and do not invent evidence. End with confidence (low/medium/high) and unresolved questions.",
        f"TASK:\\n{task}\\n\\nFIRST-ROUND SPECIALIST OUTPUTS:\\n{pack(drafts)}"
        f"\\n\\nSECOND-ROUND TEAM REPLIES:\\n{pack(discussion)}"
        f"\\n\\nCRITIC REVIEW:\\n{critique.get('text', 'Critic failed')}",
        max_tokens, 0.15,
    )
