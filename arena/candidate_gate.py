"""Fail-closed construction and validation of cross-field transfer packets.

A candidate is schedulable only when both source records resolve, the source
contains an explicit research gap, the task is actually aligned with that source,
the method paper is lexically relevant to the gap, and the inferred fields differ.
This deterministic gate is a triage rule, not a claim of scientific validity.
"""
import re
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .research import infer_research_field, _tokens

CONTENT_STOP = {
    "about", "above", "after", "again", "against", "along", "also", "among",
    "and", "any", "are", "around", "because", "been", "before", "being",
    "below", "between", "both", "but", "can", "could", "did", "does", "doing",
    "during", "each", "either", "else", "enough", "especially", "etc", "every",
    "few", "for", "from", "further", "had", "has", "have", "having", "here",
    "how", "however", "into", "its", "itself", "just", "less", "many", "may",
    "might", "more", "most", "much", "must", "neither", "not", "only", "other",
    "our", "out", "over", "own", "per", "same", "several", "should", "since",
    "some", "such", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "thus", "too", "under",
    "until", "upon", "using", "very", "was", "were", "what", "when", "where",
    "which", "while", "who", "whom", "whose", "why", "will", "with", "within",
    "without", "would", "your", "paper", "papers", "study", "studies",
    "approach", "approaches", "method", "methods", "proposed", "present",
    "research", "work", "system", "systems", "model", "models", "framework",
    "frameworks", "based", "results", "result", "using", "used", "use",
    "provide", "provides", "provided", "show", "shows", "shown", "demonstrate",
    "demonstrates", "demonstrated", "perform", "complete", "scientific",
    "discover", "discovery", "cross", "field", "fields", "require", "requires",
    "required", "independent", "mechanism", "mechanisms", "principle",
    "principles", "verification", "assessment", "assessments", "candidate",
    "candidates", "mission", "task", "agent", "agents", "intelligence",
}
STRONG_GAP_MARKERS = (
    "limitation", "limitations", "future work", "further work",
    "remains unclear", "remain unclear", "remains an open", "open problem",
    "does not address", "do not address", "not addressed", "cannot address",
    "unable to", "lack of", "limited by", "we leave", "left for future",
    "requires further", "needs further", "not been studied", "not previously",
    "not been previously", "prohibitively expensive", "prohibitively costly",
    "infeasible", "prohibitive cost",
)

class CandidatePacket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gap_id: str = Field(min_length=1, max_length=32)
    source_reference: str = Field(pattern=r"^R[1-9][0-9]*$")
    method_reference: str = Field(pattern=r"^R[1-9][0-9]*$")
    source_title: str = Field(min_length=8, max_length=220)
    method_title: str = Field(min_length=8, max_length=220)
    source_field: str = Field(min_length=3, max_length=64)
    method_field: str = Field(min_length=3, max_length=64)
    gap_statement: str = Field(min_length=20, max_length=700)
    method_abstract: str = Field(min_length=40, max_length=1800)
    matched_terms: list[str] = Field(min_length=3, max_length=12)
    relevance_score: float = Field(ge=0.15, le=1.0)
    source_evidence_level: str
    method_evidence_level: str
    verified_excerpts: list[dict] = Field(default_factory=list, max_length=4)
    status: str = "ready_for_independent_assessment"

def _content_terms(value):
    return {
        token for token in re.findall(r"[a-z][a-z0-9]{2,}", str(value or "").lower())
        if token not in CONTENT_STOP
    }

def build_candidate_packets(candidates, gaps, papers, task_query="", evidence_registry=None,
                           min_relevance=0.15, max_packets=3):
    """Return only complete, task-aligned packets plus explicit rejection diagnostics."""
    gap_map = {item.get("gap_id"): item for item in gaps or [] if isinstance(item, dict)}
    paper_map = {item.get("reference"): item for item in papers or [] if isinstance(item, dict)}
    task_terms = _content_terms(task_query)
    packets, rejected = [], []
    for candidate in candidates or []:
        reason = None
        if not isinstance(candidate, dict):
            rejected.append({"candidate": str(candidate)[:100], "reason": "candidate is not an object"})
            continue
        gap_id = candidate.get("gap_id")
        gap = gap_map.get(gap_id)
        source_ref = candidate.get("source_reference")
        method_ref = candidate.get("method_reference")
        source = paper_map.get(source_ref)
        method = paper_map.get(method_ref)
        if not task_terms:
            reason = "no specific technical research question was extracted from the mission"
        elif not gap:
            reason = "candidate references no known structured research gap"
        elif not source or not method:
            reason = "source or method reference does not resolve to a retrieved paper"
        elif source_ref == method_ref:
            reason = "source and method references must be distinct"
        statement = str((gap or {}).get("statement") or "")
        lowered = statement.lower()
        if reason is None and not any(marker in lowered for marker in STRONG_GAP_MARKERS):
            reason = "source sentence is not an explicit limitation or open research gap"
        source_text = str((source or {}).get("title", "")) + " " + str((source or {}).get("abstract", ""))
        method_title = str((method or {}).get("title", ""))
        method_abstract = str((method or {}).get("abstract", ""))
        source_field = infer_research_field(source or {}).get("field", "unknown")
        method_field = infer_research_field(method or {}).get("field", "unknown")
        if reason is None and len(task_terms & _content_terms(source_text)) < 2:
            reason = "source paper is not demonstrably aligned with the mission's technical concepts"
        if reason is None and (source_field == "unknown" or method_field == "unknown"):
            reason = "source or method research field is ambiguous"
        if reason is None and source_field == method_field:
            reason = "source and method papers are not from distinct inferred fields"
        gap_terms = _content_terms(statement)
        method_terms = _content_terms(method_title + " " + method_abstract)
        overlap = gap_terms & method_terms
        title_overlap = gap_terms & _content_terms(method_title)
        score = len(overlap) / max(1, len(gap_terms))
        if reason is None and (len(overlap) < 3 or not title_overlap or score < min_relevance):
            reason = "method paper does not meet the minimum gap-specific relevance threshold"
        if reason:
            rejected.append({
                "gap_id": gap_id, "source_reference": source_ref,
                "method_reference": method_ref, "reason": reason,
                "relevance_score": round(score, 4),
                "matched_terms": sorted(overlap)[:12],
            })
            continue
        refs = {source_ref, method_ref}
        excerpts = [
            dict(item) for item in evidence_registry or []
            if item.get("reference") in refs and item.get("verbatim_match")
            and item.get("excerpt")
        ][:4]
        payload = {
            "gap_id": gap_id, "source_reference": source_ref,
            "method_reference": method_ref,
            "source_title": str(source.get("title") or "")[:220],
            "method_title": method_title[:220],
            "source_field": source_field, "method_field": method_field,
            "gap_statement": statement[:700],
            "method_abstract": method_abstract[:1800],
            "matched_terms": sorted(overlap)[:12],
            "relevance_score": round(score, 4),
            "source_evidence_level": "full_text" if source.get("full_text_status") == "fetched" else "abstract_only",
            "method_evidence_level": "full_text" if method.get("full_text_status") == "fetched" else "abstract_only",
            "verified_excerpts": excerpts,
        }
        try:
            packets.append(CandidatePacket.model_validate(payload).model_dump())
        except ValidationError as exc:
            rejected.append({
                "gap_id": gap_id, "source_reference": source_ref,
                "method_reference": method_ref, "reason": "candidate packet schema validation failed",
                "validation_errors": exc.errors(include_url=False)[:4],
            })
        if len(packets) >= max(1, min(int(max_packets), 5)):
            break
    return {
        "packets": packets,
        "rejected": rejected,
        "threshold": {"minimum_relevance": min_relevance, "minimum_content_term_overlap": 3,
                      "requires_title_overlap": True, "requires_explicit_gap": True,
                      "requires_task_aligned_source": True, "requires_distinct_known_fields": True},
        "status": "ready" if packets else "blocked_no_valid_candidate_packets",
    }
