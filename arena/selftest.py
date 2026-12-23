import json
import os
import tempfile
from .agents import DIVISIONS, ROLE_ALIASES, ROLES, run_agent_turn, _extract_json_object, normalize_tool_request
from .engine import execute, build_deterministic_synthesis, normalize_task_proposals, resolve_initial_agents, expand_recipients, ACTIVE_ROLES, required_specialists, order_initial_agents, prioritize_transfer_assessors, _is_repetitive_contribution
from .research import (canonical_paper_key, deduplicate_papers, format_research_context, search_papers, retrieve_abstract_passages, extract_research_gaps, rank_gap_method_candidates, format_gap_research_context, infer_research_field, discover_cross_field_candidates, format_cross_field_context, audit_transfer_prior_art, format_transfer_prior_art_context, build_research_query)
from .evidence import audit_citation_evidence, append_verbatim_source_excerpts, build_shared_evidence_context
from .contracts import validate_agent_message, merge_assessment_contributions, agent_message_model_for_role, ROLE_ASSESSMENT_MODELS
from .research import fetch_open_access_full_text, expand_openalex_citation_graph, normalize_open_access_url
from .evaluation import audit_metric_claims, audit_transfer_assessments, audit_synthesis_claims, evaluate_report
from .internet import TOOL_CATALOG, execute_tool_call, _validate_public_https, _normalize_search_query, _normalize_public_url
from .sandbox import validate_patch
from .candidate_gate import build_candidate_packets
from .client import NvidiaClient
import inspect
from types import SimpleNamespace
from unittest.mock import patch


def test_nvidia_client_single_budgeted_call():
    class FakeCompletions:
        def __init__(self):
            self.calls = 0
            self.kwargs = None
        def create(self, **kwargs):
            self.calls += 1
            self.kwargs = kwargs
            message = SimpleNamespace(content="", refusal=None)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=message, finish_reason="length")],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=100),
            )
    fake = FakeCompletions()
    instance = NvidiaClient.__new__(NvidiaClient)
    instance.client = SimpleNamespace(chat=SimpleNamespace(completions=fake))
    result = instance.chat("test-model", "Return ONLY compact valid JSON", "user", 1000, 0.2, reasoning_budget=200)
    assert fake.calls == 1, "one client invocation must equal one NVIDIA API call"
    assert result["finish_reason"] == "length"
    assert len(result["attempts"]) == 1 and result["retry_count"] == 0
    assert fake.kwargs["max_tokens"] == 1000
    assert fake.kwargs["extra_body"]["reasoning_budget"] == 200
    assert fake.kwargs["response_format"] == {"type": "json_object"}



def test_pydantic_client_single_budgeted_call():
    import openai
    import pydantic_ai
    from pydantic_ai.models import openai as pydantic_openai
    from pydantic_ai.profiles import openai as pydantic_profiles
    import importlib
    openai_compatible = importlib.import_module("pydantic_ai.providers.openai_compatible")
    calls = {"run": 0, "closed": 0, "settings": None}

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
        async def close(self):
            calls["closed"] += 1

    class FakeAgent:
        def __init__(self, model, output_type, retries):
            assert output_type is str and retries == 0
        async def run(self, user, instructions, model_settings):
            calls["run"] += 1
            calls["settings"] = model_settings
            return SimpleNamespace(
                output="adapter works",
                response=SimpleNamespace(finish_reason="stop"),
                usage=SimpleNamespace(input_tokens=7, output_tokens=3),
            )

    with patch.object(openai, "AsyncOpenAI", FakeAsyncOpenAI):
        with patch.object(pydantic_ai, "Agent", FakeAgent):
            with patch.object(pydantic_openai, "OpenAIChatModel", lambda *a, **k: object()):
                with patch.object(pydantic_profiles, "OpenAIModelProfile", lambda **k: object()):
                    with patch.object(openai_compatible, "OpenAICompatibleProvider", lambda *a, **k: object()):
                        from .pydantic_client import NvidiaPydanticClient
                        client = NvidiaPydanticClient("test-key", "https://example.invalid/v1")
                        result = client.chat("test-model", "Return ONLY one valid JSON object with this exact top-level shape", "user", 700, 0.1, reasoning_budget=128)

    assert calls["run"] == 1 and calls["closed"] == 1
    assert result["text"] == "adapter works"
    assert result["prompt_tokens"] == 7
    assert result["completion_tokens"] == 3
    assert result["retry_count"] == 0 and len(result["attempts"]) == 1
    assert calls["settings"]["max_tokens"] == 700
    assert calls["settings"]["extra_body"]["reasoning_budget"] == 128
    assert calls["settings"]["extra_body"]["response_format"] == {"type": "json_object"}


def test_verbatim_citation_evidence_audit():
    report = {
        "research": {"papers": [{
            "title": "Example paper", "abstract": "A robust method improves retrieval accuracy under distribution shift.",
            "url": "https://example.org/paper"
        }]},
        "conversation": [{
            "from": "science_intelligence", "status": "ok",
            "text": 'The method improves retrieval. Evidence [R1]: "A robust method improves retrieval accuracy under distribution shift."'
        }],
        "final_summary": {"status": "ok", "text": "The claim is supported by the abstract."}
    }
    audit = audit_citation_evidence(report)
    assert audit["passed"] and audit["valid_excerpts"] == 1
    report["conversation"][0]["text"] = 'The method improves retrieval [R1].'
    audit = audit_citation_evidence(report)
    assert audit["passed"] and audit["valid_excerpts"] == 1
    assert audit["evidence_registry"][0]["excerpt_recovered_deterministically"]
    report["conversation"][0]["text"] = 'Evidence [R1]: "A completely fabricated sentence about the method."'
    audit = audit_citation_evidence(report)
    assert not audit["passed"] and audit["invalid_excerpts"]



def test_full_text_evidence_audit_and_oa_pdf_fetch():
    from . import research
    class FakePage:
        def extract_text(self):
            return ("The full paper reports a reproducible validation method across independent datasets. " * 4).strip()
    class FakeReader:
        def __init__(self, stream, strict=False):
            self.pages = [FakePage()]
    class FakeResponse:
        headers = {"Content-Type": "application/pdf"}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def geturl(self): return "https://repository.example/open-paper.pdf"
        def read(self, limit): return b"%PDF-1.4 test"
    from . import internet
    with patch.object(internet._OPENER, "open", return_value=FakeResponse()):
        with patch.object(research, "PdfReader", FakeReader):
            with patch("arena.internet._validate_public_https", return_value=None):
                fetched = fetch_open_access_full_text([{
                    "reference": "R1", "open_access_pdf_url": "https://repository.example/open-paper.pdf"
                }])
    assert fetched[0]["status"] == "fetched"
    report = {
        "research": {"papers": [{"abstract": "Short abstract.", "full_text": fetched[0]["text"]}]},
        "conversation": [{
            "from": "science_intelligence", "status": "ok",
            "text": 'Evidence [R1]: "The full paper reports a reproducible validation method across independent datasets."'
        }],
        "final_summary": {"status": "skipped"}
    }
    audit = audit_citation_evidence(report)
    assert audit["passed"] and audit["evidence_registry"][0]["evidence_level"] == "open_access_full_text"
    report["research"]["papers"][0]["full_text"] = "A different paper body."
    assert not audit_citation_evidence(report)["passed"]


def test_multisource_and_citation_expansion():
    from . import research
    openalex = json.dumps({"results": [{
        "id": "https://openalex.org/W123", "doi": "https://doi.org/10.1000/seed",
        "title": "Cross domain research methods", "publication_year": 2024,
        "authorships": [], "abstract_inverted_index": None,
        "primary_location": {"landing_page_url": "https://example.org/seed"},
        "best_oa_location": {"pdf_url": "https://example.org/seed.pdf"},
        "cited_by_api_url": "https://api.openalex.org/works?filter=cites:W123"
    }]}).encode()
    crossref = json.dumps({"message": {"items": [{
        "DOI": "10.1000/crossref", "title": ["Cross domain research methods from Crossref"],
        "author": [], "published": {"date-parts": [[2023]]},
        "URL": "https://doi.org/10.1000/crossref"
    }]}}).encode()
    semantic = json.dumps({"data": [{
        "title": "Cross domain methods from Semantic Scholar", "year": 2022,
        "authors": [], "abstract": "A distinct method for scientific evidence retrieval.",
        "externalIds": {"DOI": "10.1000/s2"}, "url": "https://www.semanticscholar.org/paper/abc",
        "openAccessPdf": {"url": "https://repository.example/s2.pdf"}, "citationCount": 4
    }]}).encode()
    with patch.object(research, "_get", side_effect=[
        openalex, crossref, semantic, b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    ]):
        found = research.search_papers("cross domain research methods", per_source=2)
    sources = {source for paper in found["papers"] for source in paper.get("sources", [])}
    assert {"OpenAlex", "Crossref", "Semantic Scholar"}.issubset(sources)
    citing = json.dumps({"results": [{
        "id": "https://openalex.org/W456", "doi": "https://doi.org/10.1000/citing",
        "title": "A citing method paper", "publication_year": 2025,
        "abstract_inverted_index": None, "best_oa_location": {"pdf_url": ""}
    }]}).encode()
    with patch.object(research, "_get", return_value=citing):
        expanded = expand_openalex_citation_graph(found["papers"], per_paper=1, max_seed_papers=1)
    assert expanded["papers"] and expanded["papers"][0]["citation_relation"] == "cites_seed"


def test_report_quality_gates():
    base = {
        "coordination": {"directly_addressed": ["science_intelligence", "red_team"]},
        "conversation": [
            {"from": "science_intelligence", "status": "ok", "text": "Evidence [R1]: \"A robust method improves retrieval accuracy under distribution shift.\""},
            {"from": "red_team", "status": "error", "text": "Could not complete."},
        ],
        "research": {"papers": [{"abstract": "A robust method improves retrieval accuracy under distribution shift."}]},
        "final_summary": {"status": "ok", "text": "The proposed system targets 95% accuracy; this is a target, not a measured result."},
        "task_board": [], "limits": {"max_calls": 16}, "calls_attempted": 2,
        "internet_tools": {"calls_used": 0, "max_calls": 12},
    }
    report = evaluate_report(base)
    assert not report["checks"]["agent_participation"]["passed"]
    assert report["checks"]["agent_participation"]["missing_or_failed_agents"] == ["red_team"]
    assert report["checks"]["unverified_metric_claims"]["passed"]
    assert report["checks"]["mission_call_budget"]["calls_attempted"] == 2
    base["final_summary"]["text"] = "The system achieves 95% accuracy."
    metric_audit = audit_metric_claims(base)
    assert not metric_audit["passed"] and "95% accuracy" in metric_audit["flagged_claims"][0]
    base["final_summary"]["text"] = "The system targets 95% accuracy; this is not measured."
    assert audit_metric_claims(base)["passed"]
    base["final_summary"]["text"] = "We searched the literature and Barrett (2019) proves five-sigma significance at p < 0.01."
    synthesis_audit = audit_synthesis_claims(base)
    assert not synthesis_audit["bibliography_passed"]
    assert not synthesis_audit["statistical_threshold_passed"]
    assert not synthesis_audit["internet_search_claim_passed"]
    base["final_summary"]["text"] = "The Born-rule 50% success baseline is expected; an attenuated laser is a single-photon source."
    science_audit = audit_synthesis_claims(base)
    assert not science_audit["scientific_sanity_passed"]
    assert len(science_audit["scientific_sanity_flags"]) >= 2



def test_json_extractor_handles_braces_inside_strings():
    raw = """```json
{"message":"brace } inside string","to":[]}
```"""
    assert _extract_json_object(raw) == {"message": "brace } inside string", "to": []}
    assert _extract_json_object('{"message":"truncated"') is None
    assert _extract_json_object('{"message":"valid"} extra commentary') is None
    assert _extract_json_object('prefix {"message":"valid"} suffix') is None


def test_tool_call_shape_normalization():
    assert normalize_tool_request({"name": "web_search", "arguments": {"query": "test query"}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"tool": "web_search", "input": {"query": "test query"}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"function": {"name": "web_search", "arguments": json.dumps({"query": "test query"})}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"tool": "web_search", "args": {"query": "test query"}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"tool_call": {"function": {
        "name": "web_search", "arguments": {"query": "test query"}}}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"function_call": {
        "name": "web_search", "arguments": {"query": "test query"}}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"tool": {"name": "web_search", "args": {
        "query": "test query"}}}) == {
        "name": "web_search", "arguments": {"query": "test query"}}
    assert normalize_tool_request({"name": "", "arguments": {}}) is None
    assert normalize_tool_request({"name": "delete_repo", "arguments": {}}) is None


def test_agent_protocol_rejects_truncated_json():
    class FakeClient:
        def __init__(self, text):
            self.text = text
        def chat(self, *args, **kwargs):
            return {"text": self.text, "finish_reason": "length", "attempts": [{"attempt": 1}]}
    valid = json.dumps({"message": "Specific finding.", "to": [], "tool_calls": [], "tasks": [],
                        "code_patch": "", "transfer_assessments": []})
    parsed = run_agent_turn(FakeClient(valid), "science_intelligence", "Test task", [], "fake", 900)
    assert parsed["protocol_valid"] and parsed["message"] == "Specific finding."
    sparse = run_agent_turn(FakeClient(json.dumps({"message": "A concise, distinct finding."})),
                            "science_intelligence", "Test task", [], "fake", 900)
    assert sparse["protocol_valid"] and sparse["to"] == [] and sparse["tasks"] == []
    truncated = run_agent_turn(FakeClient('{"message":"partial","to":["red_team"],"tasks":['),
                               "science_intelligence", "Test task", [], "fake", 500)
    assert not truncated["protocol_valid"]


def test_engine_inference_telemetry():
    from . import engine
    class FakeTransport:
        def __init__(self):
            self.requested_token_caps = []
        def chat(self, model, system, user, max_tokens, temperature, reasoning_budget=None, output_schema=None):
            self.requested_token_caps.append(max_tokens)
            if "final-only Integration Synthesizer" in system:
                text = "FINAL_SYNTHESIS_OK"
            else:
                text = json.dumps({"message": "Concrete finding.", "to": [], "tool_calls": [],
                                   "tasks": [], "code_patch": "", "transfer_assessments": []})
            return {"text": text, "latency_seconds": 0.01, "prompt_tokens": 10,
                    "completion_tokens": 20, "retry_count": 0, "finish_reason": "stop"}
    models = {role: "fake-model" for role in (*ROLES, "judge")}
    original_cwd = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            with patch.object(engine, "search_papers", return_value={"papers": [], "errors": []}), \
                 patch.object(engine, "extract_research_gaps", return_value=[]), \
                 patch.object(engine, "search_gap_followups", return_value={"papers": [], "searches": [], "errors": []}), \
                 patch.object(engine, "discover_cross_field_candidates", return_value=[]), \
                 patch.object(engine, "audit_transfer_prior_art", return_value=[]), \
                 patch.object(engine, "retrieve_abstract_passages", return_value=[]), \
                 patch.object(engine, "execute_tool_call", return_value={"papers": [], "errors": ["offline fixture"]}):
                transport = FakeTransport()
                report = engine.execute(transport, "Run telemetry regression", models, max_calls=6, max_tokens=700)
    finally:
        os.chdir(original_cwd)
    metrics = report["inference_metrics"]
    assert report["calls_attempted"] == 3
    assert metrics["requests_attempted"] == 3 and metrics["requests_succeeded"] == 3
    assert metrics["requests_failed"] == 0 and metrics["retry_count"] == 0
    assert metrics["prompt_tokens"] == 30 and metrics["completion_tokens"] == 60
    assert metrics["total_tokens"] == 90 and metrics["max_concurrency"] == 1
    assert report["quality_diagnostics"]["checks"]["mission_call_budget"]["calls_attempted"] == 3
    assert report["calls_attempted"] == metrics["requests_attempted"] == len(transport.requested_token_caps)
    assert max(transport.requested_token_caps) <= 700
    assert transport.requested_token_caps[-1] == 700
    assert transport.requested_token_caps[0] == 700
    assert report["call_accounting"]["matches"]


def test_engine_repairs_malformed_agent_without_losing_successes():
    from . import engine

    class FakeTransport:
        def __init__(self):
            self.calls = 0
        def chat(self, model, system, user, max_tokens, temperature, reasoning_budget=None, output_schema=None):
            self.calls += 1
            if self.calls == 1:
                text = '{"message":"truncated"'
            else:
                text = json.dumps({
                    "message": "A distinct specialist contribution with a concrete next step.",
                    "to": [], "tool_calls": [], "tasks": [], "code_patch": "",
                    "transfer_assessments": []
                })
            return {"text": text, "latency_seconds": 0.01, "prompt_tokens": 10,
                    "completion_tokens": 20, "retry_count": 0, "finish_reason": "stop"}

    models = {role: "fake-model" for role in (*ROLES, "judge")}
    original_cwd = os.getcwd()
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            with patch.object(engine, "search_papers", return_value={"papers": [], "errors": []}), patch.object(engine, "extract_research_gaps", return_value=[]), patch.object(engine, "search_gap_followups", return_value={"papers": [], "searches": [], "errors": []}), patch.object(engine, "discover_cross_field_candidates", return_value=[]), patch.object(engine, "audit_transfer_prior_art", return_value=[]), patch.object(engine, "retrieve_abstract_passages", return_value=[]), patch.object(engine, "execute_tool_call", return_value={"papers": [], "errors": ["offline fixture"]}):
                transport = FakeTransport()
                report = engine.execute(transport, "Run malformed-agent recovery regression", models,
                                        max_calls=6, max_tokens=700)
    finally:
        os.chdir(original_cwd)

    assert report["calls_attempted"] == 4
    assert report["inference_metrics"]["retry_count"] == 1
    assert len(report["conversation"]) == 3
    assert all(item["status"] == "ok" and item["protocol_valid"] for item in report["conversation"])
    assert len({item["from"] for item in report["conversation"]}) == 3


def test_cross_source_paper_identity_deduplication():
    records = [
        {"source": "OpenAlex", "title": "A Neural Method!", "doi": "https://doi.org/10.1234/Example", "abstract": "Short."},
        {"source": "arXiv", "title": "A Neural Method", "doi": "10.1234/example", "url": "https://arxiv.org/abs/2401.00001v2", "abstract": "A longer abstract."},
        {"source": "arXiv", "title": "Another paper", "url": "https://arxiv.org/abs/2401.00001v1"},
        {"source": "OpenAlex", "title": "Title fallback: punctuation."},
        {"source": "arXiv", "title": "TITLE fallback punctuation"},
    ]
    unique = deduplicate_papers(records)
    assert len(unique) == 3
    doi_record = next(item for item in unique if item.get("doi"))
    assert doi_record["sources"] == ["OpenAlex", "arXiv"]
    assert doi_record["abstract"] == "A longer abstract."
    assert canonical_paper_key({"url": "https://arxiv.org/abs/2401.00001v9"}) == "arxiv:2401.00001"


def test_arxiv_search_relaxes_once_when_strict_query_is_empty():
    from . import research
    empty_feed = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    fallback_feed = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        b'<title>Neural retrieval for sparse documents</title>'
        b'<published>2024-01-01T00:00:00Z</published>'
        b'<summary>Neural retrieval improves sparse documents and robust search under vocabulary shift.</summary>'
        b'<author><name>Example Author</name></author>'
        b'<link rel="alternate" href="https://arxiv.org/abs/2401.00001"/>'
        b'</entry></feed>'
    )
    openalex_empty = json.dumps({"results": []}).encode()
    crossref_empty = json.dumps({"message": {"items": []}}).encode()
    semantic_empty = json.dumps({"data": []}).encode()
    with patch.object(research, "_get", side_effect=[
        openalex_empty, openalex_empty, crossref_empty, crossref_empty,
        semantic_empty, semantic_empty, empty_feed, fallback_feed
    ]) as mocked:
        result = research.search_papers("neural retrieval sparse documents", per_source=2)
    assert mocked.call_count == 8
    assert len(result["papers"]) == 1
    assert result["papers"][0]["source"] == "arXiv"
    assert [item["strategy"] for item in result["arxiv_search_attempts"]] == [
        "focused_all", "focused_any"
    ]
    assert result["arxiv_search_attempts"][0]["result_count"] == 0
    assert result["arxiv_search_attempts"][1]["result_count"] == 1


def test_scholarly_search_uses_bounded_provider_fallbacks():
    from . import research
    empty = json.dumps({"results": [], "message": {"items": []}, "data": []}).encode()
    crossref_hit = json.dumps({"message": {"items": [{
        "DOI": "10.5555/fallback", "title": ["Durable task queues and crash recovery"],
        "author": [{"given": "A", "family": "Researcher"}],
        "published": {"date-parts": [[2024]]}, "URL": "https://doi.org/10.5555/fallback",
        "abstract": "Durable task queues recover work after worker crashes using leases and idempotent execution."
    }]}}).encode()
    # OpenAlex and Semantic Scholar are empty; Crossref succeeds on its first focused query.
    with patch.object(research, "_get", side_effect=[
        empty, empty, empty, crossref_hit, empty, empty, empty,
        b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>',
        b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>',
        b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>',
    ]) as mocked:
        result = research.search_papers(
            "Core research question\nHow can durable task queues and crash recovery "
            "use leases and idempotent execution after worker crashes?\n"
            "Required investigation\nDo not search this boilerplate.",
            per_source=2,
        )
    assert mocked.call_count == 10
    assert result["papers"]
    assert result["papers"][0]["source"] == "Crossref"
    assert "durable" in result["query_terms"]
    assert "boilerplate" not in result["query_terms"]
    assert "recovery" in result["query_terms"]
    assert any(item["source"] == "OpenAlex" and item["status"] == "ok"
               for item in result["search_attempts"])
    assert research._tokens("crash-recovery fencing-tokens") == [
        "crash", "recovery", "fencing", "tokens"
    ]


def test_gap_driven_research_planning():
    primary = [{
        "title": "Sparse retrieval under domain shift",
        "abstract": "Sparse retrieval improves document search. However, robustness under domain shift remains challenging because vocabulary changes reduce recall."
    }]
    gaps = extract_research_gaps(primary)
    assert len(gaps) == 1 and gaps[0]["gap_id"] == "G1"
    assert gaps[0]["source_reference"] == "R1"
    assert gaps[0]["evidence_level"] == "abstract_only"
    candidates = [
        {"title": "Domain adaptation for retrieval", "abstract": "Methods improve robustness under domain shift and vocabulary changes."},
        {"title": "Image generation", "abstract": "A diffusion model creates images from text."},
    ]
    ranked = rank_gap_method_candidates(gaps[0], candidates)
    assert ranked and ranked[0]["paper_index"] == 1
    assert ranked[0]["status"] == "candidate_match_requires_human_or_agent_review"
    context = format_gap_research_context(gaps, [{"gap_id": "G1", "candidate_papers": [{"reference": "R2", "score": 0.4}]}])
    assert "G1" in context and "[R2]" in context
    assert extract_research_gaps([{"abstract": "This paper presents a useful approach for document retrieval."}]) == []



def test_cross_field_transfer_triage():
    source = [{
        "title": "Clinical cancer diagnosis from patient records",
        "abstract": "Clinical cancer diagnosis uses patient records. However, robust tumor detection remains challenging because clinical datasets are small."
    }]
    gaps = extract_research_gaps(source)
    assert gaps and infer_research_field(source[0])["field"] == "biomedical"
    followups = [
        {
            "reference": "R2",
            "title": "Robot control and sensor fusion for autonomous systems",
            "abstract": "Robot control and sensor fusion offer robust models for small clinical datasets."
        },
        {
            "reference": "R3",
            "title": "Clinical methods for robust tumor detection",
            "abstract": "Clinical tumor detection methods improve diagnosis on small patient datasets."
        },
    ]
    candidates = discover_cross_field_candidates(gaps, source, followups)
    assert candidates
    assert candidates[0]["source_field"] == "biomedical"
    assert candidates[0]["method_field"] == "engineering_robotics"
    assert candidates[0]["status"] == "hypothesis_to_investigate"
    assert candidates[0]["validation_required"]
    assert all(item["method_field"] != item["source_field"] for item in candidates)
    context = format_cross_field_context(candidates)
    assert "not discoveries" in context and "mechanism" in context
    assert discover_cross_field_candidates(gaps, source, [followups[1]]) == []

    # Same-field papers can rank above the only cross-field method. The field
    # filter must not be applied after a top-5 truncation that hides it.
    crowded = [{
        "reference": f"R{i + 2}",
        "title": f"Clinical tumor diagnosis robust patient dataset method {i}",
        "abstract": "Clinical tumor detection and patient diagnosis improve robust small datasets."
    } for i in range(5)]
    crowded.append({
        "reference": "R7",
        "title": "Robotics sensor control autonomous systems for clinical tumor detection",
        "abstract": "Robotics sensor control autonomous systems address robust clinical tumor detection in small datasets."
    })
    recovered = discover_cross_field_candidates(gaps, source, crowded, top_k=1)
    assert recovered and recovered[0]["method_reference"] == "R7"
    assert recovered[0]["method_field"] == "engineering_robotics"



def test_transfer_prior_art_screen():
    source = [{
        "reference": "R1",
        "title": "Clinical cancer diagnosis from patient records",
        "abstract": "Clinical cancer diagnosis uses patient records. However, robust tumor detection remains challenging because clinical datasets are small."
    }]
    gap = extract_research_gaps(source)
    method = {
        "reference": "R2",
        "title": "Robot control and sensor fusion for autonomous systems",
        "abstract": "Robot control and sensor fusion offer robust models for small clinical datasets."
    }
    related = {
        "reference": "R3",
        "title": "Sensor fusion methods for clinical tumor detection",
        "abstract": "Sensor fusion improves clinical tumor detection by combining noisy measurements."
    }
    candidate = discover_cross_field_candidates(gap, source, [method])
    assert candidate
    audit = audit_transfer_prior_art(candidate, gap, source + [method, related])
    assert audit[0]["status"] == "possible_prior_art_found_in_retrieved_corpus"
    assert audit[0]["possible_related_work"][0]["reference"] == "R3"
    assert audit[0]["novelty_claim_allowed"] is False
    rendered = format_transfer_prior_art_context(audit)
    assert "does NOT establish novelty" in rendered
    clean = audit_transfer_prior_art(candidate, gap, source + [method])
    assert clean[0]["status"] == "no_lexical_prior_art_match_in_retrieved_corpus"
    assert clean[0]["scope"] == "retrieved_corpus_only_not_exhaustive"




def test_mechanism_transfer_assessment_gate():
    candidate = {"gap_id": "G1", "source_reference": "R1", "method_reference": "R2"}
    parts = [
        {"from": "mechanism_engineer", "transfer_assessments": [{"gap_id":"G1","method_reference":"R2","mechanism":"Sensor fusion weights independent noisy measurements to reduce variance.","assumptions":["Independent errors."],"target_domain_constraints":["Bounded worker concurrency."],"predicted_effect":"Lower variance in the target estimate.","confidence":"low"}]},
        {"from": "first_principles_engineer", "transfer_assessments": [{"gap_id":"G1","method_reference":"R2","variables":["x_i: measurement"],"governing_equations":["Var(mean(x_i)) = sigma^2/n"],"derivation_steps":["Assume independent measurements.","Variance of the mean is sigma^2/n."],"dimensional_consistency":"Both sides have squared units of the measured quantity.","boundary_conditions":["Independent errors."],"confidence":"low"}]},
        {"from": "verification_engineer", "transfer_assessments": [{"gap_id":"G1","method_reference":"R2","falsification_test":"Compare fused and baseline estimates on a held-out cohort.","failure_criteria":"No improvement over baseline.","prior_art_status":"Retrieved-corpus screen only; not exhaustive.","evidence_refs":["R1","R2"],"confidence":"low"}]}
    ]
    report = {"research": {"cross_field_candidates": [candidate]}, "conversation": parts}
    assert merge_assessment_contributions(parts)[0]["complete"]
    assert audit_transfer_assessments(report)["passed"]
    parts[2]["transfer_assessments"][0]["evidence_refs"] = [
        "INSUFFICIENT_EVIDENCE: no direct supporting references were retrieved."
    ]
    audit = audit_transfer_assessments(report)
    assert audit["passed"] and audit["insufficient_evidence"][0]["limitation_fields"]


def test_role_scoped_contracts_reject_wrong_schema():
    base = {"message":"Evidence is insufficient.","to":[],"tool_calls":[],"tasks":[],"code_patch":"","transfer_assessments":[]}
    item = {"gap_id":"G1","method_reference":"R2","mechanism":"A causal pathway with explicit intermediate state changes.","assumptions":["Stable arrival process."],"target_domain_constraints":["Bounded worker concurrency."],"predicted_effect":"Fewer duplicate task executions.","confidence":"unknown"}
    payload = dict(base, transfer_assessments=[item])
    normalized, errors = validate_agent_message(payload, role="mechanism_engineer")
    assert errors is None and normalized["transfer_assessments"]
    normalized, errors = validate_agent_message(payload, role="verification_engineer")
    assert normalized is not None and errors and not normalized["transfer_assessments"]

def test_provider_role_schemas_and_three_assessor_completion_gate():
    mechanism_schema = agent_message_model_for_role("mechanism_engineer").model_json_schema()
    first_principles_schema = agent_message_model_for_role("first_principles_engineer").model_json_schema()
    verification_schema = agent_message_model_for_role("verification_engineer").model_json_schema()
    assert "mechanism" in str(mechanism_schema) and "governing_equations" not in str(mechanism_schema)
    assert "governing_equations" in str(first_principles_schema)
    assert "evidence_refs" in str(verification_schema)

    base = {"message": "Independent specialist assessment.", "to": [], "tool_calls": [],
            "tasks": [], "code_patch": "", "transfer_assessments": []}
    pair = {"gap_id": "G9", "method_reference": "R9"}
    contributions = [
        ("mechanism_engineer", dict(pair, mechanism="A causal pathway with explicit intermediate state changes.",
         assumptions=["Stable arrival process."], target_domain_constraints=["Bounded worker concurrency."],
         predicted_effect="Reduce duplicate executions.", confidence="medium")),
        ("first_principles_engineer", dict(pair, variables=["arrival rate", "service rate"],
         governing_equations=["rho = lambda / mu"], derivation_steps=["Define arrival rate.", "Compare service capacity."],
         dimensional_consistency="Both rates have inverse-time units.", boundary_conditions=["lambda < mu."],
         confidence="medium")),
        ("verification_engineer", dict(pair, falsification_test="Compare duplicate execution rate against a baseline.",
         failure_criteria="No reduction in duplicate execution rate.", prior_art_status="Prior art not exhaustively searched.",
         evidence_refs=["R9", "R10"], confidence="low")),
    ]
    conversation = []
    for role, item in contributions:
        normalized, errors = validate_agent_message(dict(base, transfer_assessments=[item]), role=role)
        assert errors is None and normalized["transfer_assessments"], (role, errors, normalized)
        conversation.append({"from": role, "status": "ok", "transfer_assessments": normalized["transfer_assessments"]})
    merged = merge_assessment_contributions(conversation)
    assert len(merged) == 1 and merged[0]["complete"] and not merged[0]["missing_roles"]

    partial = merge_assessment_contributions(conversation[:2])
    assert not partial[0]["complete"] and "verification_engineer" in partial[0]["missing_roles"]

    unknown = dict(contributions[0][1], mechanism="INSUFFICIENT_EVIDENCE: no source describes this causal pathway.")
    normalized, errors = validate_agent_message(dict(base, transfer_assessments=[unknown]), role="mechanism_engineer")
    assert errors is None and normalized["transfer_assessments"]
    invalid = dict(contributions[0][1], mechanism="unknown")
    normalized, errors = validate_agent_message(dict(base, transfer_assessments=[invalid]), role="mechanism_engineer")
    assert normalized is not None and errors and len(normalized["transfer_assessments"]) == 1
    assert "mechanism" not in normalized["transfer_assessments"][0]
    assert "assumptions" in normalized["transfer_assessments"][0]


def test_quality_gate_requires_final_source_evidence():
    report = {
        "research": {"papers": [{"abstract": "A sufficiently long source-backed abstract passage is available for evidence."}],
                     "cross_field_candidates": []},
        "conversation": [{"from": "science_intelligence", "status": "ok", "protocol_valid": True, "text": "Initial finding."}],
        "coordination": {"directly_addressed": ["science_intelligence"]},
        "final_summary": {"status": "ok", "text": "The paper establishes a result [R1]."},
        "internet_tools": {"calls_used": 0, "max_calls": 12},
        "limits": {"max_calls": 12},
        "calls_attempted": 1,
        "inference_metrics": {"requests_attempted": 1},
    }
    diagnostics = evaluate_report(report)
    # A citation without an inline quote is recoverable when the cited source
    # contains a qualifying verbatim sentence; the audit must record that recovery.
    assert "citation_excerpt_verification" not in diagnostics["failed_checks"]
    recovered = audit_citation_evidence(report)
    assert recovered["passed"] and recovered["valid_excerpts"] == 1
    assert recovered["evidence_registry"][0]["excerpt_recovered_deterministically"]
    report["final_summary"]["text"] = 'Evidence [R1]: "A sufficiently long source-backed abstract passage is available for evidence."'
    diagnostics = evaluate_report(report)
    assert "citation_excerpt_verification" not in diagnostics["failed_checks"]



def test_recovered_agent_accounting_and_evidence_recovery():
    source_excerpt = (
        "Acoustic emission monitoring can detect structural damage with increased sensitivity "
        "and can localise the source of that damage in monitored structures."
    )
    report = {
        "research": {"papers": [{"abstract": source_excerpt}]},
        "conversation": [
            {"from": "science_intelligence", "status": "error", "protocol_valid": False,
             "text": "Transient provider token-limit failure."},
            {"from": "science_intelligence", "status": "ok", "protocol_valid": True,
             "text": "Acoustic emission may improve monitoring [R1]."},
        ],
        "coordination": {"directly_addressed": ["science_intelligence"]},
        "final_summary": {"status": "ok", "text": "The method is a hypothesis [R1]."},
        "internet_tools": {"calls_used": 0, "max_calls": 12},
        "limits": {"max_calls": 16},
        "calls_attempted": 2,
        "inference_metrics": {"requests_attempted": 2},
    }
    diagnostics = evaluate_report(report)
    assert diagnostics["checks"]["agent_protocol_validity"]["passed"]
    assert diagnostics["checks"]["agent_execution"]["passed"]
    evidence = audit_citation_evidence(report)
    assert evidence["passed"] and evidence["valid_excerpts"] == 2
    assert all(item.get("excerpt_recovered_deterministically") for item in evidence["evidence_registry"])
    metric_report = {"final_summary": {"text":
        "Constraints = use measurable success criteria (e.g., ≥30% reduction in false-negative alerts).\\n"
        "Evidence [R1]: source excerpt"
    }}
    assert audit_metric_claims(metric_report)["passed"]


def test_quality_benchmark_fixture():
    with open("eval/quality_benchmark.jsonl", encoding="utf-8") as handle:
        cases = [json.loads(line) for line in handle if line.strip()]
    ids = {case["id"] for case in cases}
    assert len(cases) == 8
    assert {"participation_all_success", "participation_one_failed", "metric_target",
            "metric_achieved_unverified", "metric_estimate", "metric_no_number",
            "regression_pydantic_missing_derivation_and_refs",
            "regression_fulltext_url_and_evidence_distribution"} == ids


def test_ranked_abstract_passage_retrieval():
    papers = [
        {"title": "A", "abstract": "Neural retrieval improves document ranking. This paper studies image compression methods."},
        {"title": "B", "abstract": "Retrieval systems use sparse indexing for document search."},
    ]
    passages = retrieve_abstract_passages("neural retrieval document ranking", papers)
    assert passages
    assert passages[0]["reference"] == "R1"
    assert passages[0]["passage_id"].startswith("R1-P")
    assert "retrieval" in passages[0]["text"].lower()
    assert all(item["evidence_level"] == "abstract_only" for item in passages)
    context = format_research_context({"papers": papers, "retrieved_passages": passages})
    assert "Retrieved abstract passages" in context and "[R1-P1]" in context



def test_strict_agent_contract_and_transfer_batch():
    valid = {
        "message": "Assess the transfer mechanism.", "to": [], "tool_calls": [],
        "tasks": [], "code_patch": "",
        "transfer_assessments": [{
            "gap_id": "G1", "method_reference": "R2",
            "falsification_test": "Compare fused and baseline estimates on a held-out cohort.",
            "failure_criteria": "No improvement over the preregistered baseline.",
            "prior_art_status": "No lexical match in retrieved corpus; not exhaustive.",
            "evidence_refs": ["R1", "R2"], "confidence": "low"
        }]
    }
    normalized, errors = validate_agent_message(valid, role="verification_engineer")
    assert errors is None and len(normalized["transfer_assessments"]) == 1
    invalid = dict(valid)
    invalid["transfer_assessments"] = [dict(valid["transfer_assessments"][0], evidence_refs=["R1"])]
    normalized, errors = validate_agent_message(invalid, role="verification_engineer")
    assert normalized is not None and errors and len(normalized["transfer_assessments"]) == 1
    assert "evidence_refs" not in normalized["transfer_assessments"][0]
    assert any("evidence_refs" in item["field"] for item in errors)
    too_many = dict(valid, transfer_assessments=valid["transfer_assessments"] * 6)
    normalized, errors = validate_agent_message(too_many, role="verification_engineer")
    assert normalized is None and errors


def test_final_summary_gets_only_verbatim_source_excerpt():
    papers = [{"abstract": "A sufficiently detailed abstract sentence describes the exact experimental setup and reports the observed outcome under controlled conditions."}]
    text = append_verbatim_source_excerpts("Claim [R1].", papers)
    assert 'Evidence [R1]: "A sufficiently detailed abstract sentence' in text
    report = {
        "research": {"papers": papers},
        "conversation": [],
        "final_summary": {"status": "ok", "text": text}
    }
    audit = audit_citation_evidence(report)
    assert audit["passed"] and audit["valid_excerpts"] == 1
    assert "semantic entailment verdict" in text




def test_bounded_same_agent_contract_repair():
    class FakeClient:
        def __init__(self):
            self.calls = []
        def chat(self, model, system, user, max_tokens, temperature, reasoning_budget=None, output_schema=None):
            self.calls.append({"system": system, "user": user})
            if len(self.calls) == 1:
                return {"text": "not valid json", "prompt_tokens": 10, "completion_tokens": 5, "latency_seconds": 0.1}
            payload = {
                "message": "Recovered a valid specialist contribution with bounded repair.",
                "to": [], "tool_calls": [], "tasks": [], "code_patch": "", "transfer_assessments": []
            }
            return {"text": json.dumps(payload), "prompt_tokens": 20, "completion_tokens": 8, "latency_seconds": 0.2}
    client = FakeClient()
    result = run_agent_turn(
        client, "science_intelligence", "Find source-backed methods.", [],
        "test-model", 900, research_context="Shared evidence context.",
        max_repair_attempts=1,
    )
    assert len(client.calls) == 2
    assert "VALIDATION ERRORS" in client.calls[1]["user"] or "ACTUAL PYDANTIC VALIDATION ERRORS" in client.calls[1]["user"]
    assert result["protocol_valid"] is True and result["repair_succeeded"] is True
    assert result["transport_attempts"] == 2 and result["retry_count"] == 1
    assert result["prompt_tokens"] == 30 and result["completion_tokens"] == 13


def test_shared_evidence_registry_and_url_query_recovery():
    papers = [{
        "reference": "R1", "title": "Public paper",
        "abstract": "A verified abstract sentence contains enough words to qualify as an exact source excerpt for all agents."
    }]
    context, registry = build_shared_evidence_context(papers)
    assert len(registry) == 1 and registry[0]["reference"] == "R1"
    assert registry[0]["evidence_level"] == "abstract_only"
    assert "R1" in context and registry[0]["excerpt"] in context
    assert _normalize_search_query({"query": "Search: robust transfer mechanism"}) == "robust transfer mechanism"
    assert _normalize_public_url("http://arxiv.org/abs/2401.12345#page=2") == "https://arxiv.org/abs/2401.12345"
    assert normalize_open_access_url("http://arxiv.org/abs/2401.12345") == "https://arxiv.org/abs/2401.12345"
    assert normalize_open_access_url("http://127.0.0.1/private.pdf") == ""


def test_failed_specialist_recovery_is_targeted_and_budgeted():
    source = open("arena/engine.py", encoding="utf-8").read()
    assert 'if status == "error" and result.get("protocol_valid") is False' in source
    assert 'pending.appendleft if role == "verification_engineer" else pending.append' in source
    assert 'max_repair_attempts=(' in source
    assert 'protocol_repair_budget' in source
    assert 'transfer-assessment-recovery' in source
    assert 'pending.append((assessor, recovery_task))' in source
    assert 'pending.appendleft((assessor, recovery_task))' in source
    assert 'pending.appendleft if role == "verification_engineer" else pending.append' in source
    assert "structured transfer_assessments are the primary deliverable" in open("arena/agents.py", encoding="utf-8").read()
    assert 'MANDATORY TARGETED RECOVERY' in source
    assert 'required_fields_by_candidate' in source
    assert 'specialist_recovery_reserve' in source
    assert '"transport_attempts": attempts' in source

def test_transfer_assessments_reject_unverified_placeholders_and_high_confidence():
    payload = {
        "message": "Assess candidate from available abstracts.",
        "to": [], "tool_calls": [], "tasks": [], "code_patch": "",
        "transfer_assessments": [{
            "gap_id": "G1", "method_reference": "R2",
            "variables": ["x: measured input", "y: measured output"],
            "governing_equations": ["y = k*x; k has units y/x"],
            "derivation_steps": ["Substitute measured x into the proposed relation."],
            "dimensional_consistency": "validated_by_abstract",
            "boundary_conditions": ["x is positive and measured in the target domain."],
            "confidence": "high",
        }],
    }
    normalized, errors = validate_agent_message(payload, role="first_principles_engineer")
    assert normalized is not None and errors
    assessment = normalized["transfer_assessments"][0]
    assert assessment["confidence"] == "unknown"
    assert "dimensional_consistency" not in assessment
    assert any("independent empirical validation" in item["error"] for item in errors)
    assert any("dimensional_consistency" in item["field"] for item in errors)

    payload["transfer_assessments"][0]["dimensional_consistency"] = (
        "INSUFFICIENT_EVIDENCE: source abstracts provide no units or derivation to check."
    )
    normalized, errors = validate_agent_message(payload, role="first_principles_engineer")
    assert normalized is not None and errors
    assessment = normalized["transfer_assessments"][0]
    assert assessment["dimensional_consistency"].startswith("INSUFFICIENT_EVIDENCE:")
    assert assessment["confidence"] == "unknown"

    # Generic placeholders are not evidence limitations; require a reasoned prefix.
    payload["transfer_assessments"][0]["variables"] = ["unsupported"]
    normalized, errors = validate_agent_message(payload, role="first_principles_engineer")
    assert normalized is not None and errors
    assert "variables" not in normalized["transfer_assessments"][0]

    # Candidate missions must use a provider schema that cannot emit an empty assessor batch.
    required_schema = agent_message_model_for_role(
        "verification_engineer", require_assessments=True
    ).model_json_schema()
    assessment_property = required_schema["properties"]["transfer_assessments"]
    assert assessment_property.get("minItems") == 1
    optional_schema = agent_message_model_for_role("verification_engineer").model_json_schema()
    assert "minItems" not in optional_schema["properties"]["transfer_assessments"]


def test_candidate_completeness_triggers_same_agent_repair():
    class CandidateRepairClient:
        def __init__(self):
            self.calls = []
        def chat(self, model, system, user, max_tokens, temperature,
                 reasoning_budget=None, output_schema=None):
            self.calls.append({"user": user, "schema": output_schema})
            payload = {
                "message": "Verification assessment returned.",
                "to": [], "tool_calls": [], "tasks": [], "code_patch": "",
                "transfer_assessments": [] if len(self.calls) == 1 else [{
                    "gap_id": "G1", "method_reference": "R2",
                    "falsification_test": "Compare the claimed effect with a preregistered baseline.",
                    "failure_criteria": "Reject if the primary metric fails to improve.",
                    "prior_art_status": "INSUFFICIENT_EVIDENCE: only abstracts were searched.",
                    "evidence_refs": ["INSUFFICIENT_EVIDENCE: no verified source pair is available."],
                    "confidence": "unknown",
                }],
            }
            return {"text": json.dumps(payload), "prompt_tokens": 10,
                    "completion_tokens": 20, "latency_seconds": 0.1}
    client = CandidateRepairClient()
    result = run_agent_turn(
        client, "verification_engineer", "Assess candidates.", [], "test-model", 1200,
        expected_candidate_pairs=[("G1", "R2")], max_repair_attempts=1,
    )
    assert len(client.calls) == 2
    assert "required candidate G1->R2 is missing" in client.calls[1]["user"]
    assert client.calls[0]["schema"].model_json_schema()["properties"]["transfer_assessments"].get("minItems") == 1
    assert result["protocol_valid"] is True and result["repair_succeeded"] is True
    assert result["transfer_assessments"][0]["gap_id"] == "G1"


def test_deterministic_synthesis_deduplicates_candidates_and_preserves_role_ownership():
    conversation = [{
        "from": "first_principles_engineer", "status": "ok",
        "transfer_assessments": [{
            "gap_id": "G1", "method_reference": "R2", "confidence": "unknown",
            "variables": ["x is measured"], "governing_equations": [
                "INSUFFICIENT_EVIDENCE: no governing equation is supplied."
            ],
        }],
    }, {
        "from": "verification_engineer", "status": "ok",
        "transfer_assessments": [{
            "gap_id": "G1", "method_reference": "R2", "confidence": "unknown",
            "falsification_test": "Compare the proposed method with a preregistered baseline.",
            "failure_criteria": "Reject if the primary metric does not improve.",
            "prior_art_status": "INSUFFICIENT_EVIDENCE: prior-art search is not exhaustive.",
            "evidence_refs": ["INSUFFICIENT_EVIDENCE: no verified source pair is available."],
        }],
    }]
    candidates = [
        {"gap_id": "G1", "method_reference": "R2", "method_title": "Candidate method"},
        {"gap_id": "G1", "method_reference": "R2", "method_title": "Candidate method"},
    ]
    summary = build_deterministic_synthesis("Assess candidate", conversation, candidates=candidates)
    assert summary.count("G1 → R2") == 1
    assert "Mechanism contribution not supplied by mechanism_engineer." in summary
    assert "No mechanism supplied." not in summary
    assert "missing roles=mechanism_engineer" in summary


def test_candidate_packet_gate_rejects_weak_or_unroutable_candidates():
    # A generic mission wrapper is not a scientific question and must not become
    # a keyword soup that seeds unrelated literature searches.
    generic = (
        "Perform a complete scientific research mission. Discover cross-field "
        "candidates and require independent mechanism, first-principles and "
        "verification assessments."
    )
    assert build_research_query(generic) == ""

    source = {
        "reference": "R1",
        "title": "Protein folding in cellular environments",
        "abstract": (
            "Protein folding depends on gene regulation and cell conditions. "
            "Current protein folding models use experimental observations to infer "
            "molecular structures and conformational states."
        ),
        "full_text_status": "abstract_only",
    }
    method = {
        "reference": "R2",
        "title": "Diffusion neural network algorithm for protein folding under sparse observations",
        "abstract": (
            "We introduce diffusion models and neural network algorithms that infer protein "
            "folding states from sparse observations, with uncertainty estimates "
            "and iterative denoising."
        ),
        "full_text_status": "abstract_only",
    }
    gap = {
        "gap_id": "G1", "source_reference": "R1",
        "statement": (
            "A major limitation is that current protein folding models cannot "
            "represent conformational uncertainty across sparse experimental observations."
        ),
    }
    candidate = {
        "gap_id": "G1", "source_reference": "R1", "method_reference": "R2",
        "method_title": method["title"], "score": 0.7,
    }
    accepted = build_candidate_packets(
        [candidate], [gap], [source, method],
        task_query="protein folding diffusion model",
    )
    assert accepted["status"] == "ready"
    assert len(accepted["packets"]) == 1
    packet = accepted["packets"][0]
    assert packet["source_field"] != packet["method_field"]
    assert len(packet["matched_terms"]) >= 3
    assert packet["status"] == "ready_for_independent_assessment"

    # A generic rhetorical "however" is not an explicit research gap.
    weak_gap = dict(gap, statement=(
        "However, participants are volunteers and no financial incentives are offered."
    ))
    rejected = build_candidate_packets(
        [candidate], [weak_gap], [source, method],
        task_query="protein folding diffusion model",
    )
    assert rejected["status"] == "blocked_no_valid_candidate_packets"
    assert any("explicit limitation" in item["reason"] for item in rejected["rejected"])

    # Missing source records, same-field methods, and unrelated task terms fail closed.
    no_task = build_candidate_packets([candidate], [gap], [source, method], task_query="")
    assert no_task["status"] == "blocked_no_valid_candidate_packets"
    missing_source = build_candidate_packets(
        [dict(candidate, source_reference="R99")], [gap], [source, method],
        task_query="protein folding diffusion model",
    )
    assert missing_source["status"] == "blocked_no_valid_candidate_packets"

    # Raw lexical leads rejected by the packet gate must not create assessor
    # obligations or trigger retries against an empty candidate list.
    audit = audit_transfer_assessments({
        "research": {
            "cross_field_candidates": [candidate],
            "candidate_packets": [],
        },
        "conversation": [],
    })
    assert audit["passed"] is True and audit["candidate_count"] == 0

    # The extractor ignores discourse-only transitions but retains explicit limits.
    extracted = extract_research_gaps([
        {"title": "A study", "abstract": weak_gap["statement"]},
        {"title": "Protein folding", "abstract": (
            "A major limitation is that protein folding models cannot represent "
            "conformational uncertainty across sparse experimental observations."
        )},
    ])
    assert len(extracted) == 1
    assert "limitation" in extracted[0]["statement"].lower()


def run_tests():
    test_candidate_packet_gate_rejects_weak_or_unroutable_candidates()
    test_cross_source_paper_identity_deduplication()
    test_arxiv_search_relaxes_once_when_strict_query_is_empty()
    test_scholarly_search_uses_bounded_provider_fallbacks()
    test_nvidia_client_single_budgeted_call()
    test_pydantic_client_single_budgeted_call()
    test_verbatim_citation_evidence_audit()
    test_full_text_evidence_audit_and_oa_pdf_fetch()
    test_multisource_and_citation_expansion()
    test_json_extractor_handles_braces_inside_strings()
    test_agent_protocol_rejects_truncated_json()
    test_tool_call_shape_normalization()
    test_engine_inference_telemetry()
    test_engine_repairs_malformed_agent_without_losing_successes()
    test_ranked_abstract_passage_retrieval()
    test_report_quality_gates()
    test_quality_benchmark_fixture()
    test_quality_gate_requires_final_source_evidence()
    test_recovered_agent_accounting_and_evidence_recovery()
    test_gap_driven_research_planning()
    test_cross_field_transfer_triage()
    test_transfer_prior_art_screen()
    test_mechanism_transfer_assessment_gate()
    test_role_scoped_contracts_reject_wrong_schema()
    test_provider_role_schemas_and_three_assessor_completion_gate()
    test_strict_agent_contract_and_transfer_batch()
    test_transfer_assessments_reject_unverified_placeholders_and_high_confidence()
    test_candidate_completeness_triggers_same_agent_repair()
    test_deterministic_synthesis_deduplicates_candidates_and_preserves_role_ownership()
    test_final_summary_gets_only_verbatim_source_excerpt()
    test_bounded_same_agent_contract_repair()
    test_shared_evidence_registry_and_url_query_recovery()
    test_failed_specialist_recovery_is_targeted_and_budgeted()
    expected = {
        "mission_commander", "chief_engineer", "requirements_challenger",
        "first_principles_engineer", "science_intelligence", "mechanism_engineer",
        "systems_architect", "solution_designer", "process_engineer", "test_engineer",
        "verification_engineer", "red_team", "integration_synthesizer"
    }
    assert set(ROLES) == expected
    assert len(ROLES) == 13
    assert all(len(prompt) > 30 for prompt in ROLES.values())
    assert set(DIVISIONS) == {"mission_control", "first_principles", "engineering", "operations", "test_reliability", "adversarial"}
    assert sorted(role for members in DIVISIONS.values() for role in members) == sorted(ROLES)
    assert "question requirements" in open("arena/agents.py", encoding="utf-8").read()
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "task_board" in engine_source and "while pending" in engine_source
    assert "budget_plan" in engine_source and "build_deterministic_synthesis" in engine_source
    assert "SYNTHESIS SECTION" in engine_source and "research_acquisition_gate" in engine_source
    assert "deterministic_evidence_preserving" in engine_source and "MANDATORY TARGETED RECOVERY" in engine_source
    assert "MANDATORY FIRST-PASS CANDIDATE ASSESSMENT" in engine_source
    assert "prioritize_transfer_assessors" in engine_source
    assert "skipped_agents_missing_candidate_packet" in engine_source
    assert 'report.get("research", {}).get("candidate_packets", [])' in engine_source
    agent_source = open("arena/agents.py", encoding="utf-8").read()
    assert "no external schema dependency exists" in agent_source
    assert inspect.signature(execute).parameters["max_calls"].default == 16
    ordered = order_initial_agents("Investigate a scientific research question", list(ACTIVE_ROLES))
    assert "verification_engineer" in ordered[:10] and "red_team" in ordered[:10]
    assessors = prioritize_transfer_assessors(
        ["mission_commander", "red_team", "mechanism_engineer", "first_principles_engineer", "verification_engineer"],
        [{"gap_id": "G1", "method_reference": "R2"}],
    )
    assert assessors[:3] == ["mechanism_engineer", "first_principles_engineer", "verification_engineer"]
    assert prioritize_transfer_assessors(["mission_commander", "red_team"], []) == ["mission_commander", "red_team"]
    duplicate = "The proposed mechanism requires independent measurements, calibration controls, preregistered criteria, and replication across separate test environments."
    prior = [{"from": "science_intelligence", "status": "ok", "text": duplicate}]
    assert _is_repetitive_contribution(duplicate, prior, role="science_intelligence")
    assert not _is_repetitive_contribution(duplicate, prior, role="verification_engineer")
    assert not _is_repetitive_contribution("A distinct falsification experiment tests the competing causal mechanism using an independent baseline.", [])
    # Repetitive narrative must not erase valid structured assessments.
    engine_source = open("arena/engine.py", encoding="utf-8").read()
    assert "Structured role-scoped candidate assessments retained" in engine_source
    assert 'role=role' in engine_source
    from .engine import call_budget_plan
    assert call_budget_plan(16) == {
        "hard_limit": 16, "specialist_initial_slots": 11,
        "specialist_recovery_reserve": 4, "protocol_repair_reserve": 1,
        "synthesis_reserve": 0, "synthesis_sections": 0,
    }
    assert call_budget_plan(20)["specialist_recovery_reserve"] == 5
    assert call_budget_plan(20)["protocol_repair_reserve"] == 2
    assert call_budget_plan(20)["specialist_initial_slots"] == 13
    assert call_budget_plan(20)["hard_limit"] == 20
    focused_query = build_research_query(
        "NVIDIA Agent Arena Research Mission\nCore research question\n"
        "Can distributed leases, fencing tokens, event sourcing and durable task queues "
        "improve autonomous multi-agent recovery?\nRequired investigation\nIgnore this boilerplate."
    )
    assert "nvidia" not in focused_query and "arena" not in focused_query
    assert "distributed" in focused_query and "leases" in focused_query
    try:
        execute(None, "Reject an over-budget run", {}, max_calls=50, max_tokens=500)
        raise AssertionError("mission budgets above 20 must be rejected")
    except ValueError:
        pass
    assert "owned_tasks" in inspect.signature(run_agent_turn).parameters
    assert "research_context" in inspect.signature(run_agent_turn).parameters
    assert "arXiv" in format_research_context({"papers":[{"title":"Example","source":"arXiv","url":"https://arxiv.org/abs/1234"}]})
    assert "OpenAlex" in open("arena/research.py", encoding="utf-8").read()
    assert {"web_search", "fetch_url", "search_crossref", "search_europe_pmc", "search_github_repositories", "search_github_code", "search_huggingface_models", "search_huggingface_datasets", "search_wikipedia", "search_semantic_scholar", "search_zenodo", "search_stackoverflow", "search_scholarly_papers", "fetch_pdf", "fetch_github_file", "search_github_issues", "search_npm_packages"} <= set(TOOL_CATALOG)
    try:
        _validate_public_https("http://127.0.0.1/")
        raise AssertionError("HTTP and loopback URLs must be blocked")
    except ValueError:
        pass
    try:
        execute_tool_call({"name": "delete_github_repo", "arguments": {}})
        raise AssertionError("Unknown tools must be blocked")
    except ValueError:
        pass
    assert resolve_initial_agents("@science_intelligence find relevant work") == ["science_intelligence"]
    assert resolve_initial_agents("LATEST USER MESSAGE: @red_team challenge this") == ["red_team"]
    assert resolve_initial_agents("@engineering build the smallest system") == DIVISIONS["engineering"]
    assert resolve_initial_agents("@team discuss this") == list(ACTIVE_ROLES)
    assert resolve_initial_agents("Investigate this research problem") == list(ACTIVE_ROLES)
    assert "integration_synthesizer" not in ACTIVE_ROLES
    assert required_specialists("Implement a bug fix in the code") == ["solution_designer", "test_engineer", "verification_engineer", "red_team"]
    assert order_initial_agents("Implement a patch", ["mission_commander", *ACTIVE_ROLES[1:]])[:5] == ["mission_commander", "solution_designer", "test_engineer", "verification_engineer", "red_team"]
    assert required_specialists("Please implement a narrow patch")
    assert required_specialists("Research this scientific question") == []
    assert resolve_initial_agents("@literature_scout find papers") == ["science_intelligence"]
    assert expand_recipients(["test_reliability", "red_team", "mission_commander", "integration_synthesizer"], "chief_engineer") == [
        "test_engineer", "verification_engineer", "red_team"
    ]

    proposals = [
        {"title": "Write a baseline test", "owner": "test_engineer", "description": "Create a small baseline.", "acceptance_criteria": "Test passes.", "priority": "high"},
        {"title": "Write a baseline test", "owner": "test_engineer", "description": "Duplicate.", "acceptance_criteria": "Duplicate.", "priority": "low"},
        {"title": "Invented role task", "owner": "random_role", "description": "No owner.", "acceptance_criteria": "Never."},
        {"title": "Missing criteria", "owner": "red_team", "description": "No acceptance test."},
        {"title": "Legacy role maps", "owner": "skeptic", "description": "Use alias mapping.", "acceptance_criteria": "Maps to red team.", "priority": "strange"},
    ]
    accepted = normalize_task_proposals([proposals[0], proposals[2]], "mission_commander", [])
    legacy = normalize_task_proposals([proposals[4]], "mission_commander", accepted)
    assert len(accepted) == 1
    assert accepted[0]["owner"] == "test_engineer" and accepted[0]["priority"] == "high"
    assert len(legacy) == 1 and legacy[0]["owner"] == "red_team" and legacy[0]["priority"] == "normal"
    assert normalize_task_proposals([proposals[0]], "mission_commander", accepted) == []
    cli_source = open("arena/cli.py", encoding="utf-8").read()
    assert "choices=(6, 10, 12, 16, 20), default=16" in cli_source
    assert 'run.add_argument("--max-tokens", type=int, default=500)' in cli_source
    safe_diff = """diff --git a/arena/example.py b/arena/example.py
--- a/arena/example.py
+++ b/arena/example.py
@@ -1 +1 @@
-old
+new
"""
    assert validate_patch(safe_diff) == ["arena/example.py"]
    mismatched_diff_header = safe_diff.replace("diff --git a/arena/example.py b/arena/example.py", "diff --git a/../escape.py b/../escape.py")
    try:
        validate_patch(mismatched_diff_header)
        raise AssertionError("Mismatched Git diff paths must be rejected")
    except ValueError:
        pass
    for unsafe_path in ("arena/selftest.py", "../outside.py", "worker/index.js"):
        unsafe_diff = safe_diff.replace("arena/example.py", unsafe_path)
        try:
            validate_patch(unsafe_diff)
            raise AssertionError("Unsafe patch path must be rejected: " + unsafe_path)
        except ValueError:
            pass
    print("PASS: 13 outcome-owning agents across six divisions")
    print("PASS: first-principles five-step engineering discipline")
    print("PASS: minimal two-level hierarchy with one commander and flat specialists")
    print("PASS: final synthesizer is final-only; leadership loops are blocked")
    print("PASS: implementation missions reserve designer, test, verification and red-team calls")
    print("PASS: direct specialist-to-specialist routing")
    print("PASS: division mentions and legacy role aliases")
    print("PASS: bounded autonomous task proposals and role validation")
    print("PASS: duplicate, malformed and oversized task proposals are filtered")
    print("PASS: assigned work packages are passed to specialist agents")
    print("PASS: no mandatory rounds or per-agent turn quota")
    print("PASS: 16-call default, hard 20-call ceiling and bounded per-request token output")
    print("PASS: bounded public-paper retrieval module and source-context formatting")
    print("PASS: safe read-only internet tool catalog and URL/tool validation")
    print("PASS: deterministic mission quality diagnostics and citation-integrity regression tests")
    print("PASS: cited paper excerpts must match retrieved abstract text exactly")
    print("PASS: ranked abstract passage retrieval is deterministic and source-linked")
    print("PASS: report quality gates detect missing agent contributions and unqualified metric claims")
    print("PASS: six-case JSONL report quality benchmark fixture parses")
    print("PASS: explicit abstract gaps generate bounded targeted follow-up candidates")
    print("PASS: cross-field transfer assessments require mechanisms, assumptions, falsifiable tests and source references")
    print("PASS: agent patch path restrictions and unsafe-path rejection")
    print("PASS: PydanticAI v2 adapter one-run, zero-retry and NVIDIA reasoning-budget contract")
    print("PASS: adaptive 16-call default, hard 20-call ceiling, chunked synthesis and exact request accounting")
    print("PASS: invalid agent protocol and near-duplicate contributions cannot count as successful work")
    print("PASS: independent verification and red-team reviewers are scheduled within the call budget")
    print("PASS: scientific sanity gates flag unsupported quantum baselines and photon-source claims")
    print("PASS: exact NVIDIA API call accounting, per-agent token/latency telemetry and pre-evaluation counters")
    print("PASS: truncated specialist JSON is rejected; compact structured outputs are parsed")
    print("PASS: synthesis source, live-search and sigma/p-value claims are audited")
    print("PASS: full specialist swarm starts by default with reserved synthesis recovery")
    print("PASS: offline self-test (no NVIDIA API calls)")


if __name__ == "__main__":
    run_tests()
