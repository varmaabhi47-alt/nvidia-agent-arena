"""Small, bounded, read-only paper discovery via public arXiv and OpenAlex APIs.

No API key is required. Search failures are recorded and never block a mission.
"""
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pypdf import PdfReader

USER_AGENT = "NVIDIA-Agent-Arena/0.1 (public research discovery)"
STOP = {
    "about", "above", "after", "again", "also", "although", "among", "and", "any",
    "are", "around", "because", "been", "before", "being", "between", "both", "build",
    "but", "can", "complete", "concrete", "could", "full", "first-principles", "design", "did", "does", "doing",
    "discover", "discovery", "cross-field", "field", "fields", "find", "first", "for", "from", "give",
    "help", "however", "identify", "ideas", "independent", "initial", "into", "make",
    "mechanism", "mechanisms", "mission", "need", "our", "paper", "papers", "perform",
    "please", "possible", "principle", "principles", "problem", "propose", "relevant",
    "require", "required", "requires", "research", "scientific", "should", "specific",
    "system", "systems", "that", "their", "them", "then", "there", "these", "this",
    "those", "verification", "assessment", "assessments", "using", "what", "when",
    "where", "which", "with", "would", "your", "agent", "agents", "investigate",
    "difficult", "leads", "challenge", "assumptions", "falsifiable", "tests", "test",
    "solutions", "candidate", "candidates", "explore", "understand", "analyze",
    "analysis", "approach", "approaches", "the", "a", "an", "of", "to", "in", "on",
    "by", "as", "at", "or", "not", "no", "is", "it", "its", "was", "were", "be",
    "has", "have", "had", "do", "if", "than", "such", "other", "more",
}

def _get(url, timeout=12, max_bytes=2_000_000):
    """Bounded retry for transient throttling, server errors and network failures."""
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/atom+xml"}
    )
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("response exceeded size limit")
            return data
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in (408, 425, 429, 500, 502, 503, 504) or attempt == 2:
                raise
            retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
            try:
                delay = min(2.0, max(0.25, float(retry_after)))
            except (TypeError, ValueError):
                delay = 0.25 * (2 ** attempt)
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt == 2:
                raise
            time.sleep(0.2 * (2 ** attempt))
    raise last_error

def _abstract_from_inverted_index(index):
    if not isinstance(index, dict):
        return ""
    words = {}
    for word, positions in index.items():
        if isinstance(positions, list):
            for position in positions:
                if isinstance(position, int) and 0 <= position < 10000:
                    words[position] = word
    return " ".join(words[i] for i in sorted(words))

def _clean(text, limit):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]

def canonical_paper_key(paper):
    """Stable identity across DOI URLs, versioned arXiv URLs and title-only records."""
    doi = str(paper.get("doi") or "").strip().lower()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi)
    doi = re.sub(r"^doi:\s*", "", doi)
    doi = doi.rstrip(" .;,)")
    if doi:
        return "doi:" + doi
    url = str(paper.get("url") or "")
    match = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})(?:v[0-9]+)?", url, re.I)
    if match:
        return "arxiv:" + match.group(1)
    title = re.sub(r"[^a-z0-9]+", " ", str(paper.get("title") or "").casefold()).strip()
    return "title:" + title if title else ""


def deduplicate_papers(papers):
    """Merge duplicate records while retaining source attribution and richer metadata."""
    unique, positions = [], {}
    for incoming in papers or []:
        paper = dict(incoming)
        key = canonical_paper_key(paper)
        if not key or not paper.get("title"):
            continue
        if key not in positions:
            paper["sources"] = list(dict.fromkeys(paper.get("sources", [paper.get("source")] if paper.get("source") else [])))
            positions[key] = len(unique)
            unique.append(paper)
            continue
        current = unique[positions[key]]
        for field in ("doi", "url", "abstract", "authors", "year", "open_access_pdf_url", "pdf_url"):
            if not current.get(field) and paper.get(field):
                current[field] = paper[field]
        current["sources"] = list(dict.fromkeys(
            list(current.get("sources", [])) + list(paper.get("sources", [paper.get("source")] if paper.get("source") else []))
        ))
        if len(str(paper.get("abstract") or "")) > len(str(current.get("abstract") or "")):
            current["abstract"] = paper["abstract"]
    return unique


_QUERY_STOP = STOP | {
    "whether", "techniques", "combined", "combine", "practical", "architecture",
    "make", "long-running", "reliably", "recoverable", "crashes", "interruptions",
    "partial", "failures", "without", "losing", "successful", "results", "corrupting",
    "shared", "state", "exact", "last", "completed", "action", "mission", "research",
    "question", "investigate", "investigation", "required", "deliverables", "priority",
    "over", "number", "papers", "agents", "involved", "core", "can", "such", "using",
    "allow", "allows", "system", "systems", "agent", "agents", "autonomous",
}

def build_research_query(task):
    """Extract the user's technical question and discard mission/output boilerplate."""
    raw = str(task or "").strip()
    if not raw:
        return ""

    # Prefer explicit question/goal sections when present, but also handle plain tasks.
    section_patterns = [
        r"(?is)(?:core research question|research question|technical question)\s*[:\n-]+(.*?)(?=\n\s*(?:required investigation|required deliverables|acceptance rule|constraints|output format|priority)\b|$)",
        r"(?is)(?:mission objective|objective|problem statement)\s*[:\n-]+(.*?)(?=\n\s*(?:required investigation|required deliverables|acceptance rule|constraints|output format|priority)\b|$)",
    ]
    value = raw
    for pattern in section_patterns:
        match = re.search(pattern, raw)
        if match and len(match.group(1).strip()) >= 20:
            value = match.group(1).strip()
            break

    # If the prompt is a generated mission wrapper, remove its headers and boilerplate
    # rather than accidentally harvesting terms from acceptance criteria.
    value = re.sub(r"(?im)^\s*(?:NVIDIA Agent Arena|Research Mission|Mission|Task|User request)\s*[:#-].*$", " ", value)
    value = re.sub(r"(?is)\b(?:required investigation|required deliverables|acceptance rule|acceptance criteria|output format|success criteria|constraints)\b.*$", " ", value)
    value = re.sub(r"(?im)^\s*(?:[-*•]|\d+[.)])\s*", " ", value)
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"[^A-Za-z0-9+./# -]", " ", value)
    value = re.sub(r"\s+", " ", value).strip().lower()

    stop = _QUERY_STOP | {
        "combine", "combining", "improve", "improving", "build", "building", "create",
        "creating", "develop", "developing", "investigate", "investigating", "research",
        "question", "mission", "objective", "goal", "please", "want", "need", "using",
        "method", "methods", "approach", "approaches", "technique", "techniques",
        "system", "systems", "agent", "agents", "autonomous", "reliable", "reliability",
    }
    # Preserve meaningful multiword concepts as phrases before tokenizing.
    phrase_map = {
        "event sourcing": "event-sourcing",
        "task queue": "task-queue",
        "task queues": "task-queues",
        "fencing token": "fencing-tokens",
        "fencing tokens": "fencing-tokens",
        "lease expiry": "lease-expiry",
        "lease expiration": "lease-expiry",
        "crash recovery": "crash-recovery",
        "multi agent": "multi-agent",
        "fault tolerance": "fault-tolerance",
        "distributed systems": "distributed-systems",
    }
    for phrase, canonical in phrase_map.items():
        value = re.sub(r"\b" + re.escape(phrase) + r"\b", canonical, value)
    tokens = []
    for token in re.findall(r"[a-z][a-z0-9-]{2,}", value):
        if token not in stop and token not in tokens:
            tokens.append(token)
    # If a section extractor yielded too little, retry from the raw task after
    # stripping known wrappers. This is a deterministic fallback, not a generic query.
    if len(tokens) < 2 and value != raw.lower():
        fallback = re.sub(r"(?is)^(?:.*?)(?:mission:|task:|user request:)", " ", raw)
        fallback = re.sub(r"(?is)(?:required investigation|deliverables|acceptance criteria|output format).*", " ", fallback)
        tokens = [t for t in re.findall(r"[a-z][a-z0-9-]{2,}", fallback.lower())
                  if t not in stop and t not in tokens]
    # Stable priority ordering for technical concepts actually present in the task.
    priority = (
        "multi-agent", "distributed", "event-sourcing", "durable", "task-queues",
        "lease-expiry", "leases", "fencing-tokens", "fencing", "idempotency",
        "crash-recovery", "fault-tolerance", "orchestration", "recovery",
    )
    ordered = [term for term in priority if term in tokens]
    ordered.extend(term for term in tokens if term not in ordered)
    return " ".join(ordered[:16])[:220]

def search_papers(task, per_source=5):
    """Search four independent scholarly indexes with bounded retries and query fallbacks."""
    query = _clean(build_research_query(task), 220)
    raw_terms = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", query.lower())
    # Expand hyphenated query terms to the same tokens used for paper titles/abstracts.
    terms = list(dict.fromkeys(
        token for term in raw_terms for token in _tokens(term)
        if token not in _QUERY_STOP
    ))
    if not query or len(terms) < 2:
        return {"papers": [], "errors": ["No sufficiently specific technical terms were extracted."],
                "query_terms": terms, "search_attempts": []}

    limit = min(max(int(per_source), 1), 5)
    # Fallback query keeps the strongest domain concepts and drops lower-value tail terms.
    variants = [query]
    compact = " ".join(terms[:6])
    if compact and compact != query:
        variants.append(compact)
    if len(terms) > 3:
        variants.append(" ".join(terms[:3]))
    variants = list(dict.fromkeys(variants))
    papers, errors, attempts = [], [], []

    def record_error(source, variant, exc):
        errors.append(source + " [" + variant[:70] + "]: " + type(exc).__name__ + ": " + _clean(exc, 140))

    def openalex_records(payload):
        records = []
        for item in payload.get("results", []):
            authors = [a.get("author", {}).get("display_name", "") for a in item.get("authorships", [])[:4]]
            location = item.get("primary_location") or {}
            records.append({
                "source": "OpenAlex", "title": _clean(item.get("title"), 300),
                "year": item.get("publication_year"), "authors": authors,
                "abstract": _clean(_abstract_from_inverted_index(item.get("abstract_inverted_index")), 1800),
                "url": location.get("landing_page_url") or item.get("doi") or item.get("id") or "",
                "doi": item.get("doi"),
                "open_access_pdf_url": ((item.get("best_oa_location") or {}).get("pdf_url") or ""),
                "openalex_id": item.get("id"), "cited_by_api_url": item.get("cited_by_api_url") or "",
            })
        return records

    def crossref_records(payload):
        records = []
        for item in payload.get("message", {}).get("items", []):
            dates = (item.get("published", {}).get("date-parts") or [[]])[0]
            records.append({
                "source": "Crossref", "title": _clean((item.get("title") or [""])[0], 300),
                "year": dates[0] if dates else None,
                "authors": [(a.get("given", "") + " " + a.get("family", "")).strip()
                            for a in item.get("author", [])[:4]],
                "abstract": _clean(re.sub(r"<[^>]+>", " ", item.get("abstract", "")), 1800),
                "url": item.get("URL", ""), "doi": item.get("DOI", ""),
                "open_access_pdf_url": next((link.get("URL", "") for link in item.get("link", [])
                    if isinstance(link, dict) and "pdf" in str(link.get("content-type", "")).lower()), ""),
            })
        return records

    def semantic_records(payload):
        records = []
        for item in payload.get("data", []):
            oa, ids = item.get("openAccessPdf") or {}, item.get("externalIds") or {}
            records.append({
                "source": "Semantic Scholar", "title": _clean(item.get("title"), 300),
                "year": item.get("year"), "authors": [a.get("name", "") for a in item.get("authors", [])[:4]],
                "abstract": _clean(item.get("abstract"), 1800), "url": item.get("url", ""),
                "doi": ids.get("DOI", ""), "open_access_pdf_url": oa.get("url", ""),
                "citation_count": item.get("citationCount"),
            })
        return records

    providers = [
        ("OpenAlex", lambda q: "https://api.openalex.org/works?" + urllib.parse.urlencode({
            "search": q, "per-page": limit,
            "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,primary_location,best_oa_location,cited_by_api_url",
        }), openalex_records, "results"),
        ("Crossref", lambda q: "https://api.crossref.org/works?" + urllib.parse.urlencode({
            "query.bibliographic": q, "rows": limit,
            "select": "DOI,title,author,published,URL,abstract,link",
        }), crossref_records, "message.items"),
        ("Semantic Scholar", lambda q: "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode({
            "query": q, "limit": limit,
            "fields": "title,authors,year,abstract,externalIds,url,openAccessPdf,citationCount",
        }), semantic_records, "data"),
    ]
    for name, make_url, normalize, _ in providers:
        provider_records = []
        for variant_index, variant in enumerate(variants):
            try:
                payload = json.loads(_get(make_url(variant), timeout=18).decode("utf-8"))
                records = normalize(payload)
                attempts.append({"source": name, "query": variant, "result_count": len(records), "status": "ok"})
                provider_records.extend(records)
                query_words = set(terms)
                relevant_records = [
                    item for item in records
                    if len(query_words & set(_tokens(
                        str(item.get("title", "")) + " " + str(item.get("abstract", ""))
                    ))) >= 2
                ]
                # A successful HTTP response with irrelevant hits still gets one focused fallback.
                if relevant_records:
                    break
            except Exception as exc:
                record_error(name, variant, exc)
                attempts.append({"source": name, "query": variant, "status": "error",
                                 "error": type(exc).__name__ + ": " + _clean(exc, 120)})
                # A different query cannot cure throttling or transport failure; stop
                # retrying this provider and fall through to the next independent index.
                break
        papers.extend(provider_records)

    # arXiv supports fielded Atom queries. Use phrase-preserving terms, then a short OR fallback.
    arxiv_attempts = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    arxiv_variants = [
        ("focused_all", " AND ".join("all:" + t for t in terms[:4])),
        ("focused_any", " OR ".join("all:" + t for t in terms[:5])),
        ("short_any", " OR ".join("all:" + t for t in terms[:3])),
    ]
    for strategy, arxiv_query in arxiv_variants:
        try:
            url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({
                "search_query": arxiv_query, "start": 0, "max_results": limit,
                "sortBy": "relevance", "sortOrder": "descending",
            })
            root = ET.fromstring(_get(url).decode("utf-8"))
            entries = root.findall("a:entry", ns)
            arxiv_attempts.append({"strategy": strategy, "query": arxiv_query, "result_count": len(entries)})
            for entry in entries:
                link = next((x.attrib.get("href", "") for x in entry.findall("a:link", ns)
                             if x.attrib.get("rel") == "alternate"), "")
                authors = [_clean(x.findtext("a:name", default="", namespaces=ns), 100)
                           for x in entry.findall("a:author", ns)[:4]]
                papers.append({
                    "source": "arXiv", "title": _clean(entry.findtext("a:title", default="", namespaces=ns), 300),
                    "year": _clean(entry.findtext("a:published", default="", namespaces=ns), 4),
                    "authors": authors,
                    "abstract": _clean(entry.findtext("a:summary", default="", namespaces=ns), 1800),
                    "url": link, "doi": _clean(entry.findtext("{http://arxiv.org/schemas/atom}doi", default=""), 180),
                })
            if entries:
                break
        except Exception as exc:
            record_error("arXiv", strategy, exc)
            arxiv_attempts.append({"strategy": strategy, "status": "error",
                                   "error": type(exc).__name__ + ": " + _clean(exc, 120)})
            # A transport/server error is not query-specific; stop this index and
            # preserve the remaining provider budget for other scholarly sources.
            break

    unique = deduplicate_papers(papers)
    query_terms = set(terms)
    ranked, rejected_irrelevant = [], 0
    for paper in unique:
        title_terms = set(_tokens(paper.get("title", "")))
        abstract_terms = set(_tokens(paper.get("abstract", "")))
        overlap = query_terms & (title_terms | abstract_terms)
        title_overlap = query_terms & title_terms
        abstract_overlap = query_terms & abstract_terms
        # Require two independent topic terms, but do not demand an extra
        # abstract-only match when a title already establishes relevance.
        minimum_overlap = max(2, min(3, int(len(query_terms) * 0.15 + 0.999)))
        if len(overlap) < minimum_overlap or (
            not title_overlap and len(abstract_overlap) < minimum_overlap
        ):
            rejected_irrelevant += 1
            continue
        score = len(overlap) / max(1, len(query_terms)) + 0.2 * len(title_overlap) / max(1, len(query_terms))
        paper["search_relevance_score"] = round(score, 4)
        paper["search_relevance_terms"] = sorted(overlap)
        ranked.append(paper)
    ranked.sort(key=lambda paper: (-paper.get("search_relevance_score", 0), paper.get("title", "").casefold()))
    balanced, field_counts, deferred = [], {}, []
    for paper in ranked:
        field = infer_research_field(paper).get("field", "unknown")
        if field != "unknown" and field_counts.get(field, 0) >= 3:
            deferred.append(paper)
            continue
        balanced.append(paper)
        if field != "unknown":
            field_counts[field] = field_counts.get(field, 0) + 1
        if len(balanced) >= 10:
            break
    if len(balanced) < 10:
        balanced.extend(deferred[:10 - len(balanced)])
    return {
        "papers": balanced[:10], "errors": errors, "query_terms": terms[:16],
        "search_attempts": attempts, "arxiv_search_attempts": arxiv_attempts,
        "rejected_irrelevant_results": rejected_irrelevant,
        "relevance_filter": "minimum_two_to_four_query_term_overlap_plus_title_or_stronger_abstract_match",
    }

def normalize_open_access_url(value):
    """Repair common scholarly URL defects without weakening host/path checks."""
    raw = _clean(value, 2000)
    if not raw:
        return ""
    raw = raw.strip().strip("<>\\\"' ")
    if raw.startswith("//"):
        raw = "https:" + raw
    elif "://" not in raw:
        raw = "https://" + raw.lstrip("/")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() == "http":
        parsed = parsed._replace(scheme="https")
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        return ""
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".localhost", ".local", ".internal")):
        return ""
    try:
        import ipaddress
        address = ipaddress.ip_address(host)
        if not address.is_global:
            return ""
    except ValueError:
        pass
    return urllib.parse.urlunsplit(parsed._replace(fragment=""))


def fetch_open_access_full_text(papers, max_papers=5, max_bytes=12000000, max_pages=120, max_chars=120000):
    """Fetch legal OA full text from multiple public scholarly hosts with bounded retries."""
    results = []
    for paper in (papers or [])[:max(0, min(int(max_papers), 5))]:
        ref = paper.get("reference")
        raw_urls = [
            paper.get("open_access_pdf_url", ""),
            paper.get("pdf_url", ""),
        ]
        for location in (paper.get("oa_locations") or []) + (paper.get("locations") or []):
            if isinstance(location, dict):
                raw_urls.extend([location.get("pdf_url", ""), location.get("landing_page_url", "")])
        paper_url = str(paper.get("url") or "")
        if re.search(r"(?i)\.pdf(?:$|[?#])", paper_url):
            raw_urls.append(paper_url)
        match = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})(?:v[0-9]+)?", paper_url, re.I)
        if match:
            paper_id = match.group(1)
            raw_urls.extend([
                "https://export.arxiv.org/pdf/" + paper_id,
                "https://arxiv.org/pdf/" + paper_id + ".pdf",
            ])
        urls = list(dict.fromkeys(normalize_open_access_url(url) for url in raw_urls))
        urls = [url for url in urls if url and re.search(r"(?i)(?:\.pdf(?:$|[?#])|/files/[^/?#]+)", url)][:8]
        if not urls:
            results.append({"reference": ref, "status": "not_available", "attempted_urls": []})
            continue
        last_error, record = "No candidate could be read.", None
        attempted = []
        for url in urls:
            # A failed mirror gets one bounded retry; the next mirror is then tried.
            for retry in range(2):
                attempted.append({"url": url, "attempt": retry + 1})
                try:
                    from .internet import _validate_public_https, _OPENER
                    _validate_public_https(url)
                    request = urllib.request.Request(
                        url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,application/octet-stream"}
                    )
                    with _OPENER.open(request, timeout=18) as response:
                        final_url = normalize_open_access_url(response.geturl())
                        if final_url:
                            _validate_public_https(final_url)
                        content_type = str(response.headers.get("Content-Type", "")).lower()
                        payload = response.read(max_bytes + 1)
                    if not final_url:
                        raise ValueError("Redirect target failed public HTTPS validation")
                    if len(payload) > max_bytes:
                        raise ValueError("PDF exceeded byte limit")
                    if not payload.startswith(b"%PDF") and "pdf" not in content_type:
                        raise ValueError("URL did not return a PDF")
                    reader = PdfReader(io.BytesIO(payload), strict=False)
                    page_count = min(len(reader.pages), max_pages)
                    page_text = []
                    for page_index in range(page_count):
                        try:
                            page_text.append(reader.pages[page_index].extract_text() or "")
                        except Exception:
                            page_text.append("")
                    # Prefer the front matter plus pages that explicitly identify
                    # limitations/future work; these sections commonly occur late.
                    priority_pages = list(range(min(6, len(page_text))))
                    for page_index, page in enumerate(page_text):
                        if re.search(r"(?i)\\b(?:limitations?|future work|future research|discussion|conclusion)\\b", page):
                            priority_pages.append(page_index)
                    selected_pages = []
                    seen_pages = set()
                    for page_index in priority_pages:
                        if page_index in seen_pages:
                            continue
                        seen_pages.add(page_index)
                        selected_pages.append(page_text[page_index])
                        if sum(len(part) for part in selected_pages) >= max_chars:
                            break
                    extracted = _clean("\\n".join(selected_pages), max_chars)
                    if len(extracted) < 250:
                        raise ValueError("Insufficient extractable text")
                    record = {
                        "reference": ref, "status": "fetched", "source_url": final_url,
                        "pages_read": len(page_text), "document_pages": len(reader.pages), "text": extracted,
                        "evidence_level": "open_access_full_text",
                        "truncated": len(extracted) >= max_chars,
                        "attempted_urls": attempted,
                    }
                    break
                except Exception as exc:
                    last_error = type(exc).__name__ + ": " + _clean(exc, 160)
            if record:
                break
        results.append(record or {
            "reference": ref, "status": "failed", "reason": last_error, "attempted_urls": attempted,
        })
    return results


def expand_openalex_citation_graph(papers, per_paper=4, max_seed_papers=3):
    """Bounded forward-citation expansion using OpenAlex's public works API."""
    found, errors = [], []
    seeds = [p for p in (papers or []) if p.get("cited_by_api_url")][:max(0, min(int(max_seed_papers), 3))]
    for seed in seeds:
        url = seed.get("cited_by_api_url", "")
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.openalex.org":
            continue
        try:
            endpoint = url + ("&" if "?" in url else "?") + urllib.parse.urlencode({"per-page": min(max(int(per_paper), 1), 5)})
            payload = json.loads(_get(endpoint).decode("utf-8"))
            for item in payload.get("results", []):
                oa = item.get("best_oa_location") or {}
                found.append({
                    "source": "OpenAlex citation expansion", "title": _clean(item.get("title"), 300),
                    "year": item.get("publication_year"), "authors": [],
                    "abstract": _clean(_abstract_from_inverted_index(item.get("abstract_inverted_index")), 1800),
                    "url": (item.get("primary_location") or {}).get("landing_page_url") or item.get("doi") or item.get("id"),
                    "doi": item.get("doi"), "open_access_pdf_url": oa.get("pdf_url") or "",
                    "openalex_id": item.get("id"), "citation_relation": "cites_seed",
                })
        except Exception as exc:
            errors.append("OpenAlex citation expansion: " + type(exc).__name__ + ": " + _clean(exc, 140))
    return {"papers": deduplicate_papers(found), "errors": errors}


def _tokens(text):
    # Split hyphenated concepts consistently: query "crash-recovery" must
    # overlap with an abstract that writes "crash recovery".
    return [
        token for token in re.findall(r"[a-z][a-z0-9]{2,}", str(text or "").lower())
        if token not in STOP
    ]


def retrieve_abstract_passages(task, papers, per_paper=3):
    """Rank abstract sentences against the task using deterministic token overlap.

    This is a lightweight local retrieval baseline, not semantic search.
    It makes no network or model calls and preserves the source paper R#.
    """
    query_terms = set(_tokens(task))
    if not query_terms:
        return []
    ranked = []
    for paper_index, paper in enumerate(papers or [], 1):
        abstract = _clean(paper.get("abstract", ""), 1800)
        sentences = [
            _clean(part, 700) for part in re.split(r"(?<=[.!?])\s+", abstract)
            if len(_tokens(part)) >= 5
        ]
        candidates = []
        for sentence_index, sentence in enumerate(sentences, 1):
            terms = set(_tokens(sentence))
            overlap = query_terms & terms
            if not overlap:
                continue
            # Query coverage is weighted above raw sentence length.
            score = len(overlap) / max(len(query_terms), 1)
            score += min(len(overlap) / max(len(terms), 1), 1.0) * 0.25
            candidates.append({
                "reference": f"R{paper_index}",
                "passage_id": f"R{paper_index}-P{sentence_index}",
                "text": sentence,
                "score": round(score, 4),
                "retrieval_method": "deterministic_token_overlap",
                "evidence_level": "abstract_only",
            })
        candidates.sort(key=lambda item: (-item["score"], item["passage_id"]))
        ranked.extend(candidates[:max(1, min(int(per_paper), 5))])
    return ranked



_GAP_MARKERS = (
    "limitation", "limitations", "future work", "further work", "remains unclear",
    "remain unclear", "remains an open", "remains challenging", "remains a challenge",
    "open problem", "not address",
    "does not address", "do not address", "not addressed", "cannot address",
    "unable to", "lack of", "limited by", "we leave", "left for future",
    "requires further", "needs further", "not been studied", "not previously",
    "not been previously", "prohibitively expensive", "prohibitively costly",
    "infeasible", "prohibitive cost", "without claiming generalization", "not evaluated across", "not tested across", "not validated across", "has not been validated", "have not been validated", "future validation", "remains untested", "not yet evaluated", "not yet tested", "without claiming generalization", "does not establish generalizability", "not established across", "has not been demonstrated across", "limited to a single", "single-cell", "single cell", "only one cell", "one cell configuration",
)
_GAP_STOP = STOP | {
    "however", "although", "despite", "future", "work", "limitation", "limitations",
    "remain", "remains", "remained", "further", "study", "studies", "paper",
    "authors", "present", "proposed", "approach", "method", "methods",
}


def extract_research_gaps(papers, max_gaps=3):
    """Extract explicit limitations from fetched full text, falling back to abstracts."""
    gaps, seen = [], set()
    for paper_index, paper in enumerate(papers or [], 1):
        full_text = _clean(paper.get("full_text", ""), 120000)
        abstract = _clean(paper.get("abstract", ""), 1800)
        source_text = full_text or abstract
        evidence_level = "open_access_full_text" if full_text else "abstract_only"
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text):
            sentence = _clean(sentence, 700)
            lowered = sentence.lower()
            if not any(marker in lowered for marker in _GAP_MARKERS):
                continue
            if any(term in lowered for term in ("license applies", "copyright", "repository", "contact the authors")):
                continue
            terms = [token for token in re.findall(r"[a-z][a-z0-9-]{2,}", lowered) if token not in _GAP_STOP]
            if len(set(terms)) < 4:
                continue
            key = re.sub(r"[^a-z0-9]+", " ", lowered).strip()
            if key in seen:
                continue
            seen.add(key)
            gaps.append({"gap_id": f"G{len(gaps)+1}", "source_reference": paper.get("reference") or f"R{paper_index}",
                         "source_title": _clean(paper.get("title"), 200), "statement": sentence,
                         "query": " ".join(list(dict.fromkeys(terms))[:10]), "evidence_level": evidence_level,
                         "status": "candidate_gap_not_validated"})
            if len(gaps) >= max(1, min(int(max_gaps), 5)):
                return gaps
    return gaps

def rank_gap_method_candidates(gap, papers, top_k=3):
    """Rank follow-up abstracts against one gap using deterministic token overlap."""
    query_terms = set(_tokens(gap.get("statement", "") + " " + gap.get("query", "")))
    ranked = []
    for index, paper in enumerate(papers or [], 1):
        terms = set(_tokens(paper.get("title", "") + " " + paper.get("abstract", "")))
        overlap = query_terms & terms
        if not overlap:
            continue
        score = len(overlap) / max(len(query_terms), 1)
        score += 0.2 * len(overlap) / max(len(terms), 1)
        ranked.append({
            "paper_index": index,
            "score": round(score, 4),
            "matched_terms": sorted(overlap),
            "status": "candidate_match_requires_human_or_agent_review",
        })
    ranked.sort(key=lambda item: (-item["score"], item["paper_index"]))
    return ranked[:max(1, min(int(top_k), 20))]


def search_gap_followups(gaps, per_source=2, max_gaps=3):
    """Search public sources for method papers addressing at most three explicit gaps."""
    searches, papers, errors = [], [], []
    for gap in (gaps or [])[:max(1, min(int(max_gaps), 3))]:
        query = _clean(gap.get("query", ""), 180)
        result = search_papers(query, per_source=per_source)
        searches.append({
            "gap_id": gap.get("gap_id"),
            "query": query,
            "result_count": len(result.get("papers", [])),
            "errors": result.get("errors", []),
        })
        errors.extend(result.get("errors", []))
        for paper in result.get("papers", []):
            item = dict(paper)
            item["research_role"] = "gap_followup_candidate"
            item["target_gap_id"] = gap.get("gap_id")
            item["search_query"] = query
            papers.append(item)
    return {"searches": searches, "papers": papers, "errors": errors}


def format_gap_research_context(gaps, links):
    if not gaps:
        return "No explicit research gaps were detected in the available abstract/full-text evidence; no gap follow-up searches were run."
    lines = ["## Gap-driven follow-up research", "These are abstract-derived candidates, not validated limitations or proven solutions."]
    for gap in gaps:
        lines.extend([
            f"- {gap['gap_id']} from [{gap['source_reference']}]: {gap['statement']}",
            f"  Targeted query: {gap['query']}",
        ])
        matched = next((item for item in links if item.get("gap_id") == gap["gap_id"]), {})
        candidates = matched.get("candidate_papers", [])
        if candidates:
            lines.append("  Candidate method papers: " + ", ".join(
                f"[{item['reference']}] score={item['score']}" for item in candidates
            ))
        else:
            lines.append("  Candidate method papers: none ranked above zero token overlap.")
    return "\n".join(lines)



_FIELD_TERMS = {
    "biomedical": {"clinical", "patient", "disease", "cancer", "tumor", "protein", "gene", "cell", "medical", "diagnosis", "therapy", "drug", "biological", "biomedical", "pathology"},
    "computer_science": {"algorithm", "machine", "learning", "neural", "network", "software", "computer", "language", "retrieval", "vision", "model", "dataset", "transformer", "artificial", "intelligence"},
    "engineering_robotics": {"robot", "robotics", "control", "sensor", "mechanical", "manufacturing", "optimization", "industrial", "autonomous", "trajectory", "actuator", "engineering"},
    "materials_chemistry": {"material", "materials", "chemical", "chemistry", "molecule", "catalyst", "polymer", "alloy", "nanoparticle", "synthesis", "electrochemical"},
    "physics": {"quantum", "particle", "plasma", "optical", "photon", "magnetic", "gravitational", "physical", "physics", "spectroscopy"},
    "climate_environment": {"climate", "environmental", "ecosystem", "pollution", "atmosphere", "weather", "biodiversity", "carbon", "ecological", "hydrology"},
    "social_economics": {"economic", "economics", "social", "behavior", "behaviour", "education", "policy", "market", "finance", "organization", "society"},
    "mathematics_statistics": {"mathematical", "theorem", "proof", "statistical", "statistics", "probability", "optimization", "equation", "numerical", "inference"},
}


def infer_research_field(paper):
    """Infer a coarse field only when title/abstract keyword evidence is decisive."""
    terms = set(_tokens(str(paper.get("title", "")) + " " + str(paper.get("abstract", ""))))
    scores = {
        field: len(terms & keywords)
        for field, keywords in _FIELD_TERMS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    if not ranked or ranked[0][1] < 2:
        return {"field": "unknown", "confidence": "insufficient_keyword_evidence", "scores": scores}
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < 1:
        return {"field": "unknown", "confidence": "ambiguous_keyword_evidence", "scores": scores}
    return {"field": ranked[0][0], "confidence": "heuristic_keyword_label", "scores": scores}


def discover_cross_field_candidates(gaps, primary_papers, followup_papers, top_k=5):
    """Find lexical gap/method matches only when coarse source and candidate fields differ."""
    output = []
    for gap in (gaps or [])[:3]:
        try:
            source_index = int(str(gap.get("source_reference", "")).lstrip("R")) - 1
            source_paper = (primary_papers or [])[source_index]
        except (ValueError, IndexError, TypeError):
            continue
        source_field = infer_research_field(source_paper)
        if source_field["field"] == "unknown":
            continue
        # Rank the full bounded follow-up set before field filtering.
        # Truncating to top_k first can let same-field papers crowd out every
        # genuinely cross-field candidate below them.
        ranked = rank_gap_method_candidates(gap, followup_papers, top_k=min(len(followup_papers), 20))
        for item in ranked:
            paper_index = item["paper_index"] - 1
            if paper_index < 0 or paper_index >= len(followup_papers):
                continue
            candidate = followup_papers[paper_index]
            candidate_field = infer_research_field(candidate)
            if candidate_field["field"] == "unknown" or candidate_field["field"] == source_field["field"]:
                continue
            output.append({
                "gap_id": gap.get("gap_id"),
                "source_reference": gap.get("source_reference"),
                "source_field": source_field["field"],
                "method_reference": candidate.get("reference") or f"F{item['paper_index']}",
                "method_title": _clean(candidate.get("title"), 220),
                "method_field": candidate_field["field"],
                "field_inference": "heuristic_keyword_label",
                "score": item["score"],
                "matched_terms": item["matched_terms"],
                "status": "hypothesis_to_investigate",
                "validation_required": [
                    "verify the source limitation in full text",
                    "explain the transferable mechanism rather than surface similarity",
                    "check target-domain assumptions and boundary conditions",
                    "compare against prior work and test failure modes",
                ],
            })
    output.sort(key=lambda item: (-item["score"], item["gap_id"], item["method_reference"]))
    return output[:max(1, min(int(top_k), 20))]



def audit_transfer_prior_art(candidates, gaps, papers):
    """Screen the already-retrieved corpus for papers connecting both sides of a transfer.

    This is a lexical prior-art warning system, not a novelty search or proof of
    precedence. It makes no additional network or model calls.
    """
    gap_by_id = {item.get("gap_id"): item for item in (gaps or [])}
    results = []
    for candidate in candidates or []:
        gap = gap_by_id.get(candidate.get("gap_id"), {})
        problem_terms = set(_tokens(gap.get("statement", "") + " " + gap.get("query", "")))
        method_index = None
        for index, paper in enumerate(papers or [], 1):
            if paper.get("reference") == candidate.get("method_reference"):
                method_index = index - 1
                break
        method_paper = (papers or [])[method_index] if method_index is not None else {}
        method_terms = set(_tokens(method_paper.get("title", "") + " " + method_paper.get("abstract", "")))
        # Focus on candidate-specific method concepts, not generic query boilerplate.
        method_terms -= problem_terms
        possible = []
        for index, paper in enumerate(papers or [], 1):
            reference = paper.get("reference") or f"R{index}"
            if reference in {candidate.get("source_reference"), candidate.get("method_reference")}:
                continue
            corpus_terms = set(_tokens(paper.get("title", "") + " " + paper.get("abstract", "")))
            problem_overlap = sorted(problem_terms & corpus_terms)
            method_overlap = sorted(method_terms & corpus_terms)
            if len(problem_overlap) >= 2 and len(method_overlap) >= 2:
                possible.append({
                    "reference": reference,
                    "title": _clean(paper.get("title"), 200),
                    "problem_overlap": problem_overlap[:8],
                    "method_overlap": method_overlap[:8],
                    "status": "possible_related_prior_work",
                })
        results.append({
            "gap_id": candidate.get("gap_id"),
            "source_reference": candidate.get("source_reference"),
            "method_reference": candidate.get("method_reference"),
            "status": "possible_prior_art_found_in_retrieved_corpus" if possible else "no_lexical_prior_art_match_in_retrieved_corpus",
            "scope": "retrieved_corpus_only_not_exhaustive",
            "possible_related_work": possible[:5],
            "novelty_claim_allowed": False,
        })
    return results



def search_transfer_prior_art(candidates, gaps, max_candidates=3, per_source=3):
    """Run separate multi-index prior-art searches for the problem-method pair."""
    gap_map = {item.get("gap_id"): item for item in (gaps or [])}
    searches, papers, errors = [], [], []
    for candidate in (candidates or [])[:max(0, min(int(max_candidates), 3))]:
        gap = gap_map.get(candidate.get("gap_id"), {})
        query = _clean(
            str(gap.get("statement", "")) + " " + str(candidate.get("method_title", "")),
            220,
        )
        result = search_papers(query, per_source=per_source)
        searches.append({
            "gap_id": candidate.get("gap_id"),
            "method_reference": candidate.get("method_reference"),
            "query": query,
            "result_count": len(result.get("papers", [])),
            "providers": sorted({source for paper in result.get("papers", []) for source in paper.get("sources", [])}),
            "errors": result.get("errors", []),
        })
        errors.extend(result.get("errors", []))
        for paper in result.get("papers", []):
            item = dict(paper)
            item["research_role"] = "targeted_prior_art_candidate"
            item["target_gap_id"] = candidate.get("gap_id")
            item["target_method_reference"] = candidate.get("method_reference")
            item["search_query"] = query
            papers.append(item)
    return {"searches": searches, "papers": deduplicate_papers(papers), "errors": errors}


def format_transfer_prior_art_context(audits):
    if not audits:
        return "No cross-field transfer candidates to screen for prior work."
    lines = [
        "## Preliminary prior-work screen",
        "This checks only the papers already retrieved for this mission. No match does NOT establish novelty; no novelty claim is permitted.",
    ]
    for audit in audits:
        lines.append(f"- {audit['gap_id']} ({audit['source_reference']} -> {audit['method_reference']}): {audit['status']}.")
        for item in audit.get("possible_related_work", []):
            lines.append(
                f"  Possible related work [{item['reference']}] {item['title']}; "
                f"problem terms={', '.join(item['problem_overlap'])}; "
                f"method terms={', '.join(item['method_overlap'])}."
            )
        lines.append("  Required: run broader targeted prior-work searches before discussing novelty.")
    return "\n".join(lines)


def format_cross_field_context(candidates):
    if not candidates:
        return "No defensible cross-field candidates were identified by the current coarse field and lexical filters."
    lines = [
        "## Cross-field transfer hypotheses",
        "These are triage hypotheses, not discoveries. Field labels are keyword heuristics; lexical overlap does not establish a transferable mechanism.",
    ]
    for item in candidates:
        lines.append(
            f"- {item['gap_id']}: [{item['method_reference']}] {item['method_title']} "
            f"({item['method_field']}) may offer a method relevant to [{item['source_reference']}] "
            f"({item['source_field']}); score={item['score']}; matched={', '.join(item['matched_terms'])}."
        )
        lines.append("  Required review: " + "; ".join(item["validation_required"]) + ".")
    return "\n".join(lines)


def format_research_context(result, max_papers=8, abstract_chars=800, max_passages=2):
    papers = result.get("papers", [])
    if not papers:
        return "No papers were retrieved. Search errors: " + json.dumps(result.get("errors", []))
    passages = result.get("retrieved_passages", [])
    passage_scores = {}
    for item in passages:
        ref = item.get("reference")
        passage_scores[ref] = max(passage_scores.get(ref, 0), float(item.get("score", 0) or 0))
    required_refs = set()
    for gap in result.get("research_gaps", []):
        if gap.get("source_reference"):
            required_refs.add(gap["source_reference"])
    for candidate in result.get("cross_field_candidates", []):
        required_refs.update(ref for ref in (candidate.get("source_reference"), candidate.get("method_reference")) if ref)
    ranked = sorted(
        range(1, len(papers) + 1),
        key=lambda i: (-passage_scores.get(f"R{i}", 0), 0 if f"R{i}" in required_refs else 1, i)
    )
    selected = set(ranked[:max(1, int(max_papers))]) | {
        int(ref[1:]) for ref in required_refs if str(ref).startswith("R") and str(ref)[1:].isdigit()
    }
    blocks = []
    for i, p in enumerate(papers, 1):
        if i not in selected:
            continue
        blocks.append(
            f"[R{i}] {p.get('title')} ({p.get('year') or 'year unknown'}) | {p.get('source')}\n"
            f"Authors: {', '.join(p.get('authors') or []) or 'not supplied'}\n"
            f"URL: {p.get('url') or 'not supplied'}\nAbstract: {(p.get('abstract') or 'abstract unavailable')[:abstract_chars]}\n"
            f"Full-text status: {p.get('full_text_status', 'not_attempted')}" + (
                f"\nOpen-access full-text excerpt: {p.get('full_text', '')[:1000]}" if p.get("full_text") else ""
            )
        )
        paper_passages = [item for item in passages if item.get("reference") == f"R{i}"][:max_passages]
        if paper_passages:
            blocks.append("Retrieved abstract passages:\n" + "\n".join(
                f"[{item['passage_id']}] score={item['score']}: {item['text'][:420]}"
                for item in paper_passages
            ))
    omitted = len(papers) - len(selected)
    if omitted > 0:
        blocks.append(f"{omitted} lower-ranked records omitted from model context; all records remain in the saved report.")
    return "\n\n".join(blocks)
