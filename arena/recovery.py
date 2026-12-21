"""Bounded recovery primitives for search and mathematical transfer review."""
import re

def repair_search_query(value):
    if isinstance(value, dict):
        value = value.get("query") or value.get("question") or value.get("topic") or value.get("search_terms")
    text = re.sub(r"\\s+", " ", str(value or "")).strip()
    text = re.sub(r"^[\\W_]+|[\\W_]+$", "", text)
    return text[:240] if len(text) >= 3 else None

def validate_mechanism_math(assessment):
    required = ("variables", "governing_equations", "derivation_steps", "dimensional_consistency", "boundary_conditions")
    missing = [key for key in required if not assessment.get(key)]
    return {"passed": not missing, "missing": missing, "scope": "structural completeness only; not a mathematical proof"}
