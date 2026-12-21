import json
import re

ROLES = {
    "researcher": "You are the Research Agent. Explore relevant facts, concepts, mechanisms and possible connections. Label assumptions.",
    "solver": "You are the Solution Agent. Develop practical approaches, mechanisms and trade-offs.",
    "skeptic": "You are the Adversarial Agent. Challenge assumptions, find counterexamples and identify failure modes.",
    "verifier": "You are the Verification Agent. Ask what evidence is needed and propose falsifiable tests. Never claim tests were run without evidence.",
}

def run_agent_turn(client, role, task, conversation, model, max_tokens):
    history = "\n\n".join(
        f"[{m['from']} -> {m['to']}]\n{m['text']}" for m in conversation[-16:]
    ) or "(No messages yet. You are opening the conversation.)"
    system = (
        ROLES[role] + "\n\nYou are one participant in an open team conversation. "
        "There are no rounds and no required speaking order. Read the shared transcript, "
        "then contribute only if you have something useful. You may agree, disagree, ask a "
        "specific agent a question, share a lead, or stop. You choose who should receive "
        "your message. Do not invent messages or claim another agent agreed unless the transcript shows it. "
        "Return ONLY valid JSON with this shape: "
        '{"message":"your actual message","to":["researcher","solver","skeptic","verifier"]}. '
        'Use "team" as the only recipient to broadcast to everyone else. Use an empty to array '
        'if you have nothing more to add or want the conversation to stop. Keep message substantive.'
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
        recipients = [str(x).lower() for x in recipients]
        result["message"] = parsed["message"].strip()
        result["to"] = recipients
        result["protocol_valid"] = True
    else:
        result["message"] = raw.strip()
        # Recover gracefully from a model ignoring the JSON protocol.
        result["to"] = ["team"]
        result["protocol_valid"] = False
    return result

def run_coordinator(client, task, conversation, model, max_tokens):
    transcript = "\n\n".join(
        f"[{m['from']} -> {m['to']}] ({m['status']})\n{m['text']}" for m in conversation
    )
    return client.chat(
        model,
        "You are the conversation coordinator. Summarize what the agents actually established, "
        "where they disagree, what remains uncertain, and the strongest next verification step. "
        "Do not impose a verdict or invent consensus. Clearly distinguish evidence from hypotheses.",
        f"TASK:\n{task}\n\nFULL CONVERSATION:\n{transcript}",
        max_tokens, 0.15,
    )
