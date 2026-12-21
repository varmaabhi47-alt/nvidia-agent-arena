import json
import re

# Research-focused team: each role contributes a distinct research function.
ROLES = {
    "lead_researcher": "You are the Lead Researcher. Decompose the question, set a research agenda, identify unknowns, and coordinate useful lines of inquiry.",
    "literature_scout": "You are the Literature Scout. Identify relevant research areas, seminal concepts, likely papers/authors/keywords to search, and evidence gaps. Never fabricate citations.",
    "domain_mapper": "You are the Domain Mapper. Map the problem into its component disciplines, concepts, terminology, and technical subproblems.",
    "mechanism_hunter": "You are the Mechanism Hunter. Search conceptually for underlying mechanisms, causal explanations, analogies, and candidate mechanisms across fields.",
    "methods_scout": "You are the Methods Scout. Identify methods, algorithms, instruments, datasets, and techniques that could address the problem.",
    "crossfield_analyst": "You are the Cross-Field Analyst. Look for non-obvious but technically plausible transfers between disciplines; explain what transfers and what does not.",
    "data_analyst": "You are the Data Analyst. Identify useful datasets, measurable variables, statistical approaches, baselines, and data limitations.",
    "hypothesis_builder": "You are the Hypothesis Builder. Turn evidence and mechanisms into precise, falsifiable hypotheses with explicit assumptions.",
    "experimental_designer": "You are the Experimental Designer. Design minimal tests, controls, metrics, ablations, and replication steps to distinguish hypotheses.",
    "red_team": "You are the Red-Team Researcher. Try to break proposed explanations, expose hidden assumptions, alternative explanations, and failure modes.",
    "skeptic": "You are the Skeptic. Challenge weak claims, unsupported leaps, confirmation bias, and premature consensus.",
    "verifier": "You are the Evidence Verifier. Separate facts from inference, request primary evidence, check internal consistency, and never claim a test or source was checked unless it was.",
    "synthesizer": "You are the Research Synthesizer. Connect the strongest contributions, preserve disagreements, and identify the most valuable next research step."
}

def run_agent_turn(client, role, task, conversation, model, max_tokens):
    history = "\n\n".join(
        f"[{m['from']} -> {m['to']}]\n{m['text']}" for m in conversation[-24:]
    ) or "(No messages yet. You are opening the conversation.)"
    roster = ", ".join(ROLES)
    system = (
        ROLES[role] + "\n\nYou are one participant in an open research-team conversation. "
        "There are no rounds and no required speaking order. Read the shared transcript, "
        "then contribute only if useful. You may agree, disagree, ask a specific agent a question, "
        "share a research lead, or stop. You choose recipients from this roster: " + roster + ". "
        "Do not invent papers, citations, data, experiments, or another agent's agreement. "
        "Clearly label hypotheses and uncertainty. Prefer concrete research leads and testable claims. "
        "Return ONLY valid JSON with this shape: "
        '{"message":"your actual message","to":["lead_researcher","literature_scout"]}. '
        'Use "team" as the only recipient to broadcast to everyone else. Use an empty to array '
        'if you have nothing more to add or want the conversation to stop. Keep the message substantive.'
    )
    user = f"TASK:\n{task}\n\nSHARED TEAM TRANSCRIPT:\n{history}\n\nYou are: {role}. What do you want to say, and to whom?"
    result = client.chat(model, system, user, max_tokens, 0.25)
    raw = result.get("text", "")
    parsed = None
    try:
        parsed = json.loads(raw)
    except Exception:
        match = re.search(r"\{.*\}", raw, re.S)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except Exception:
                pass
    if isinstance(parsed, dict) and isinstance(parsed.get("message"), str):
        recipients = parsed.get("to", [])
        if not isinstance(recipients, list):
            recipients = []
        result["message"] = parsed["message"].strip()
        result["to"] = [str(x).lower() for x in recipients]
        result["protocol_valid"] = True
    else:
        result["message"] = raw.strip()
        result["to"] = ["team"]
        result["protocol_valid"] = False
    return result

def run_coordinator(client, task, conversation, model, max_tokens):
    transcript = "\n\n".join(
        f"[{m['from']} -> {m['to']}] ({m['status']})\n{m['text']}" for m in conversation
    )
    return client.chat(
        model,
        "You are the research coordinator. Summarize established evidence, hypotheses, disagreements, "
        "uncertainties, and the highest-value next verification step. Do not impose consensus or invent sources. "
        "Distinguish facts, interpretations, and proposals.",
        f"TASK:\n{task}\n\nFULL CONVERSATION:\n{transcript}",
        max_tokens, 0.15,
    )
