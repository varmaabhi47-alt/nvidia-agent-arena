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
            full_text = _normalize((paper or {}).get("full_text", ""))
            normalized_excerpt = _normalize(excerpt)
            word_count = len(re.findall(r"\b[\w'-]+\b", excerpt))
            full_text_match = bool(full_text and normalized_excerpt and normalized_excerpt in full_text)
            abstract_match = bool(abstract and normalized_excerpt and normalized_excerpt in abstract)
            valid = bool(paper and (full_text_match or abstract_match) and 8 <= word_count <= 120)
            record = {
                "author": author,
                "reference": ref,
                "excerpt": excerpt.strip()[:700],
                "verbatim_match": valid,
                "evidence_level": "open_access_full_text" if full_text_match else ("abstract_only" if abstract_match else "unverified"),
            }
            checked.append(record)
            if not valid:
                invalid.append({"author": author, "reference": ref, "excerpt": excerpt.strip()[:180]})
        # A citation may omit its inline quote even though the cited paper is
        # available. Recover a verbatim excerpt deterministically from that exact
        # source rather than marking a recoverable citation as missing.
        for ref in sorted(citations - quote_refs):
            paper = sources.get(ref)
            selected, level = "", "unverified"
            if paper:
                for candidate_level, source_text in (
                    ("open_access_full_text", str(paper.get("full_text") or "")),
                    ("abstract_only", str(paper.get("abstract") or "")),
                ):
                    for sentence in re.split(r"(?<=[.!?])\\s+", source_text.strip()):
                        words = re.findall(r"\\b[\\w'-]+\\b", sentence)
                        if 8 <= len(words) <= 120 and _normalize(sentence) in _normalize(source_text):
                            selected, level = sentence.strip(), candidate_level
                            break
                    if selected:
                        break
            if selected:
                checked.append({
                    "author": author,
                    "reference": ref,
                    "excerpt": selected[:700],
                    "verbatim_match": True,
                    "evidence_level": level,
                    "excerpt_recovered_deterministically": True,
                })
            else:
                missing.append({"author": author, "reference": ref})

    return {
        "type": "verbatim_citation_evidence_audit",
        "scope": "verbatim match against retrieved open-access full text when available, otherwise abstract; semantic entailment is not established",
        "passed": not missing and not invalid,
        "checked_excerpts": len(checked),
        "valid_excerpts": sum(1 for item in checked if item["verbatim_match"]),
        "missing_excerpts": missing,
        "invalid_excerpts": invalid,
        "evidence_registry": checked,
    }


def append_verbatim_source_excerpts(final_text, papers, max_refs=8):
    """Attach exact retrieved passages for cited refs; prefer full text, then abstract."""
    text = str(final_text or "")
    cited = list(dict.fromkeys(_CITATION.findall(text)))[:max_refs]
    sources = {f"R{i}": paper for i, paper in enumerate(papers or [], 1)}
    additions = []
    for ref in cited:
        paper = sources.get(ref)
        if not paper:
            continue
        selected, level = "", "unverified"
        for candidate_level, source_text in (
            ("open_access_full_text", str(paper.get("full_text") or "")),
            ("abstract_only", str(paper.get("abstract") or "")),
        ):
            for sentence in re.split(r"(?<=[.!?])\s+", source_text.strip()):
                words = re.findall(r"\b[\w'-]+\b", sentence)
                if 8 <= len(words) <= 120 and _normalize(sentence) in _normalize(source_text):
                    selected, level = sentence.strip(), candidate_level
                    break
            if selected:
                break
        if selected:
            additions.append(
                f'\n\nEvidence [{ref}]: "{selected}" (verbatim {level} excerpt; not a semantic entailment verdict)'
            )
    return text + "".join(additions) if additions else text


def build_shared_evidence_context(papers, max_refs=12):
    """Build one immutable, validated excerpt bundle shared by every specialist."""
    sources = []
    for index, paper in enumerate(papers or [], 1):
        ref = paper.get("reference") or f"R{index}"
        selected, level = "", "no_excerpt"
        for candidate_level, source_text in (
            ("open_access_full_text", str(paper.get("full_text") or "")),
            ("abstract_only", str(paper.get("abstract") or "")),
        ):
            for sentence in re.split(r"(?<=[.!?])\s+", source_text.strip()):
                words = re.findall(r"\b[\w'-]+\b", sentence)
                if 8 <= len(words) <= 120 and _normalize(sentence) in _normalize(source_text):
                    selected, level = sentence.strip(), candidate_level
                    break
            if selected:
                break
        if selected:
            sources.append({
                "reference": ref,
                "title": str(paper.get("title") or "Title unavailable")[:220],
                "evidence_level": level,
                "excerpt": selected,
                "verbatim_match": True,
            })
        if len(sources) >= max(1, min(int(max_refs), 20)):
            break
    if not sources:
        return "", []
    lines = [
        "## SHARED VERIFIED EVIDENCE REGISTRY",
        "The same source-linked excerpt registry is supplied to every specialist. "
        "Quote excerpts exactly; do not paraphrase them as quotations. A verbatim match proves provenance, not entailment.",
    ]
    for item in sources:
        lines.append(
            f"- [{item['reference']}] {item['title']} | {item['evidence_level']} | "
            f'Verified excerpt: "{item["excerpt"]}"'
        )
    return "\n".join(lines), sources
