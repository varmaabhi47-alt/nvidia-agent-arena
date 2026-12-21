"""Small, bounded, read-only paper discovery via public arXiv and OpenAlex APIs.

No API key is required. Search failures are recorded and never block a mission.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "NVIDIA-Agent-Arena/0.1 (public research discovery)"
STOP = {
    "about", "after", "again", "also", "and", "any", "are", "build", "could",
    "design", "does", "find", "from", "give", "help", "into", "make", "need",
    "our", "paper", "papers", "please", "research", "should", "that", "their",
    "them", "then", "there", "these", "this", "those", "using", "what", "when",
    "where", "which", "with", "would", "your", "agent", "agents", "system",
}

def _get(url, timeout=12, max_bytes=2_000_000):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/atom+xml"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("response exceeded size limit")
    return data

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

def search_papers(task, per_source=5):
    """Return up to per_source records from each public source; failures are non-fatal."""
    query = _clean(task, 220)
    terms = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", query.lower()) if w not in STOP]
    if not query or not terms:
        return {"papers": [], "errors": ["No usable research terms were found."]}

    papers, errors = [], []
    # OpenAlex public API. Abstracts are reconstructed from its inverted index.
    try:
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode({
            "search": " ".join(terms[:10]),
            "per-page": min(max(int(per_source), 1), 5),
            "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,primary_location",
        })
        payload = json.loads(_get(url).decode("utf-8"))
        for item in payload.get("results", []):
            authors = [a.get("author", {}).get("display_name", "") for a in item.get("authorships", [])[:4]]
            location = item.get("primary_location") or {}
            source = (location.get("landing_page_url") or item.get("doi") or item.get("id") or "")
            papers.append({
                "source": "OpenAlex", "title": _clean(item.get("title"), 300),
                "year": item.get("publication_year"), "authors": authors,
                "abstract": _clean(_abstract_from_inverted_index(item.get("abstract_inverted_index")), 1800),
                "url": source,
            })
    except Exception as exc:
        errors.append("OpenAlex: " + type(exc).__name__ + ": " + _clean(exc, 180))

    # arXiv Atom API. Query is bounded and XML parsing is namespace-aware.
    try:
        arxiv_query = " AND ".join("all:" + t for t in terms[:6])
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({
            "search_query": arxiv_query, "start": 0, "max_results": min(max(int(per_source), 1), 5),
            "sortBy": "relevance", "sortOrder": "descending",
        })
        root = ET.fromstring(_get(url).decode("utf-8"))
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("a:entry", ns):
            link = next((x.attrib.get("href", "") for x in entry.findall("a:link", ns)
                         if x.attrib.get("rel") == "alternate"), "")
            authors = [_clean(x.findtext("a:name", default="", namespaces=ns), 100)
                       for x in entry.findall("a:author", ns)[:4]]
            papers.append({
                "source": "arXiv", "title": _clean(entry.findtext("a:title", default="", namespaces=ns), 300),
                "year": _clean(entry.findtext("a:published", default="", namespaces=ns), 4),
                "authors": authors,
                "abstract": _clean(entry.findtext("a:summary", default="", namespaces=ns), 1800),
                "url": link,
            })
    except Exception as exc:
        errors.append("arXiv: " + type(exc).__name__ + ": " + _clean(exc, 180))

    seen, unique = set(), []
    for paper in papers:
        key = (paper.get("url") or paper.get("title", "")).lower()
        if key and key not in seen and paper.get("title"):
            seen.add(key)
            unique.append(paper)
    return {"papers": unique[:10], "errors": errors, "query_terms": terms[:10]}

def _tokens(text):
    return [
        token for token in re.findall(r"[a-z][a-z0-9-]{2,}", str(text or "").lower())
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


def format_research_context(result):
    papers = result.get("papers", [])
    if not papers:
        return "No papers were retrieved. Search errors: " + json.dumps(result.get("errors", []))
    blocks = []
    passages = result.get("retrieved_passages", [])
    for i, p in enumerate(papers, 1):
        blocks.append(
            f"[R{i}] {p.get('title')} ({p.get('year') or 'year unknown'}) | {p.get('source')}\n"
            f"Authors: {', '.join(p.get('authors') or []) or 'not supplied'}\n"
            f"URL: {p.get('url') or 'not supplied'}\nAbstract: {p.get('abstract') or 'abstract unavailable'}"
        )
        paper_passages = [item for item in passages if item.get("reference") == f"R{i}"]
        if paper_passages:
            blocks.append("Retrieved abstract passages:\n" + "\n".join(
                f"[{item['passage_id']}] score={item['score']}: {item['text']}"
                for item in paper_passages
            ))
        else:
            continue
        )
    return "\n\n".join(blocks)
