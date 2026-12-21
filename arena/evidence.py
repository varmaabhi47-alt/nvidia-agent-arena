"""Verbatim evidence checks for research citations; no model calls.

This module verifies that cited excerpts occur in the retrieved abstract text.
It does not claim to prove that an excerpt semantically entails a claim.
"""
import re
import unicodedata


_QUOTE = re.compile(
    r'Evidence\s+\[(R\d+)\]\s*:\s*["“](.{20,700}?)["”]',
    re.IGNORECASE | re.DOTALL,
)
_CITATION = re.compile(r"\[(R\d+)\]")


def _normalize(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", value).strip()


def audit_citation_evidence(report):
    """Check each cited R# in agent/final text has an exact, source-backed excerpt."""
    papers = report.get("research", {}).get("papers", [])
    sources = {f"R{i}": paper for i, paper in enumerate(papers, 1)}
    messages = []
    for item in report.get("conversation", []):
        if item.get("status") == "ok" and item.get("from") not in (None, ""):
            messages.append((str(item.get("from")), str(item.get("text", ""))))
    final = report.get("final_summary", {})
    if isinstance(final, dict) and final.get("status") == "ok":
        messages.append(("integration_synthesizer", str(final.get("text", ""))))

    checked, missing, invalid = [], [], []
    for author, text in messages:
        citations = set(_CITATION.findall(text))
        quotes = list(_QUOTE.finditer(text))
        quote_refs = set()
        for match in quotes:
            ref, excerpt = match.group(1).upper(), match.group(2)
            quote_refs.add(ref)
            paper = sources.get(ref)
            abstract = _normalize((paper or {}).get("abstract", ""))
            normalized_excerpt = _normalize(excerpt)
            word_count = len(re.findall(r"\b[\w'-]+\b", excerpt))
            valid = bool(paper and normalized_excerpt and normalized_excerpt in abstract and 8 <= word_count <= 120)
            record = {
                "author": author,
                "reference": ref,
                "excerpt": excerpt.strip()[:700],
                "verbatim_match": valid,
                "evidence_level": "abstract_only" if valid else "unverified",
            }
            checked.append(record)
            if not valid:
                invalid.append({"author": author, "reference": ref, "excerpt": excerpt.strip()[:180]})
        for ref in sorted(citations - quote_refs):
            missing.append({"author": author, "reference": ref})

    return {
        "type": "verbatim_citation_evidence_audit",
        "scope": "retrieved abstract text only; no semantic entailment or full-text verification",
        "passed": not missing and not invalid,
        "checked_excerpts": len(checked),
        "valid_excerpts": sum(1 for item in checked if item["verbatim_match"]),
        "missing_excerpts": missing,
        "invalid_excerpts": invalid,
        "evidence_registry": checked,
    }
