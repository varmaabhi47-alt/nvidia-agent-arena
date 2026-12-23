"""Bounded, read-only public internet and knowledge tools for Arena agents.

All fetched material is untrusted input. No tool writes to remote services.
"""
import html
import html.parser
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import urllib.request
from io import BytesIO
import xml.etree.ElementTree as ET

USER_AGENT = "NVIDIA-Agent-Arena/0.2 (read-only research)"
MAX_BYTES = 1_000_000
TIMEOUT = 12

TOOL_CATALOG = {
    "web_search": "Search the public web. Args: query.",
    "fetch_url": "Read a public HTTPS page. Args: url.",
    "search_wikipedia": "Search Wikipedia articles. Args: query.",
    "search_crossref": "Find scholarly works and DOI metadata. Args: query.",
    "search_europe_pmc": "Search biomedical/life-science literature. Args: query.",
    "search_huggingface_models": "Find public Hugging Face models. Args: query.",
    "search_huggingface_datasets": "Find public Hugging Face datasets. Args: query.",
    "search_github_repositories": "Find public GitHub repositories. Args: query.",
    "search_github_code": "Search code in public GitHub repositories (requires the workflow token). Args: query, optional repo='owner/name'.",
    "search_semantic_scholar": "Search scholarly papers and abstracts. Args: query.",
    "search_zenodo": "Search public research datasets, software, and records. Args: query.",
    "search_stackoverflow": "Search public Stack Overflow questions for engineering troubleshooting. Args: query.",
    "search_scholarly_papers": "Search arXiv and OpenAlex for scholarly papers. Args: query.",
    "fetch_pdf": "Extract text from a public PDF (up to 8 MB and 20 pages). Args: url.",
    "fetch_github_file": "Read a file from a public GitHub repository. Args: repo='owner/name', path, optional branch='main'.",
    "search_github_issues": "Search public GitHub issues and pull requests. Args: query, optional repo='owner/name'.",
    "search_npm_packages": "Search public npm packages. Args: query.",
}

class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

_OPENER = urllib.request.build_opener(_RedirectGuard())

def _validate_public_https(url):
    parsed = urllib.parse.urlparse(str(url))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only public HTTPS URLs are allowed.")
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and metadata hosts are blocked.")
    try:
        addresses = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Host lookup failed.") from exc
    if not addresses:
        raise ValueError("Host did not resolve.")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Private, loopback, link-local, and reserved addresses are blocked.")
    return parsed

def _get(url, headers=None, max_bytes=MAX_BYTES):
    _validate_public_https(url)
    request_headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json,application/atom+xml,application/xml,text/plain"}
    request_headers.update(headers or {})
    req = urllib.request.Request(url, headers=request_headers)
    with _OPENER.open(req, timeout=TIMEOUT) as response:
        final_url = response.geturl()
        _validate_public_https(final_url)
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("Response exceeded the one-megabyte limit.")
    return raw, final_url

def _text(value, limit=500):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]

def _normalize_search_query(raw):
    """Normalize a provider query while retaining recoverable technical terms."""
    if isinstance(raw, dict):
        for key in ("query", "question", "topic", "search_terms", "keywords", "text", "value"):
            value = raw.get(key)
            if value not in (None, "", [], {}):
                try:
                    return _normalize_search_query(value)
                except ValueError:
                    continue
        raw = " ".join(str(value) for value in raw.values() if isinstance(value, str))
    if isinstance(raw, (list, tuple)):
        raw = " ".join(str(value) for value in raw if isinstance(value, (str, int, float)))
    query = str(raw or "").replace("\\n", " ").replace("\\t", " ").strip()
    query = re.sub(r"(?is)^\s*```(?:json|text)?\s*|\s*```\s*$", " ", query)
    query = re.sub(r"(?i)^\s*(?:query|search(?: terms?)?|question|topic|keywords?)\s*[:=]\s*", "", query)
    query = re.sub(r"(?i)\b(?:query|search terms?|question|topic)\s*[:=]", " ", query)
    query = query.strip().strip("\"' ")
    query = re.sub(r"[\r\n\t]+", " ", query)
    query = re.sub(r"\s+", " ", query)
    query = re.sub(r"^[\s\W_]+|[\s\W_]+$", "", query)
    # Salvage meaningful tokens from malformed wrappers/punctuation, including short
    # domain terms such as AI; never turn an empty payload into a generic search.
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.-]{1,}", query)
    query = " ".join(dict.fromkeys(token.strip(".-+") for token in tokens if token.strip(".-+")))
    if len(query) < 2:
        raise ValueError("Search query is missing or too short after bounded normalization.")
    return query[:240]


def _query(args):
    if not isinstance(args, dict):
        return _normalize_search_query(args)
    for key in ("query", "question", "topic", "search_terms", "keywords", "text", "value"):
        value = args.get(key)
        if value not in (None, "", [], {}):
            try:
                return _normalize_search_query(value)
            except ValueError:
                pass
    raise ValueError("No usable query field was supplied.")


def _normalize_public_url(value):
    """Normalize a public link to HTTPS; normal SSRF and redirect guards still apply."""
    raw = _text(value, 1500).strip().strip("<>\"' ")
    if not raw:
        raise ValueError("A URL is required.")
    if raw.startswith("//"):
        raw = "https:" + raw
    elif "://" not in raw:
        raw = "https://" + raw.lstrip("/")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() == "http":
        parsed = parsed._replace(scheme="https")
    if parsed.scheme.lower() != "https":
        raise ValueError("Only public HTTPS URLs are allowed.")
    return urllib.parse.urlunsplit(parsed._replace(fragment=""))

class _SearchResults(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self._anchor = None
        self._capture = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and (attrs.get("class", "").find("result__a") >= 0 or attrs.get("data-testid") == "result-title-a"):
            href = attrs.get("href", "")
            parsed = urllib.parse.urlparse(href)
            if "duckduckgo.com" in (parsed.hostname or ""):
                params = urllib.parse.parse_qs(parsed.query)
                href = params.get("uddg", [href])[0]
            self._anchor = {"url": urllib.parse.unquote(href), "title": ""}
            self._capture = True
    def handle_data(self, data):
        if self._capture and self._anchor is not None:
            self._anchor["title"] += data
    def handle_endtag(self, tag):
        if tag == "a" and self._capture and self._anchor is not None:
            item = {"url": self._anchor["url"], "title": _text(self._anchor["title"], 220)}
            if item["title"] and item["url"].startswith("https://"):
                self.items.append(item)
            self._anchor = None
            self._capture = False

def web_search(args):
    query = _query(args)
    simplified = re.sub(r"[^A-Za-z0-9\s-]", " ", query)
    simplified = re.sub(r"\s+", " ", simplified).strip()
    variants = list(dict.fromkeys([query, simplified[:200], " ".join(re.findall(r"[A-Za-z0-9-]{3,}", simplified)[:8])]))
    parser = _SearchResults()
    last_error = None
    attempts = []
    for candidate in [item for item in variants if len(item) >= 3][:3]:
        for retry in range(2):
            try:
                url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": candidate})
                raw, _ = _get(url, headers={"Accept": "text/html"})
                parser = _SearchResults()
                parser.feed(raw.decode("utf-8", "replace"))
                attempts.append({"query": candidate, "attempt": retry + 1, "result_count": len(parser.items)})
                if parser.items:
                    query = candidate
                    break
            except Exception as exc:
                last_error = exc
                attempts.append({"query": candidate, "attempt": retry + 1, "error": type(exc).__name__})
        if parser.items:
            break
    if not parser.items and last_error:
        raise last_error
    results, seen = [], set()
    for item in parser.items:
        if item["url"] not in seen:
            seen.add(item["url"])
            results.append(item)
        if len(results) >= 6:
            break
    return {"query": query, "results": results, "attempts": attempts, "note": "Search snippets may be incomplete; open primary sources to verify."}

def fetch_url(args):
    url = _normalize_public_url(args.get("url"))
    raw, final_url = _get(url)
    content_type = ""
    # Keep the response bounded and extract readable text without executing scripts.
    decoded = raw.decode("utf-8", "replace")
    decoded = re.sub(r"(?is)<(script|style|noscript|svg).*?>.*?</\1>", " ", decoded)
    decoded = re.sub(r"(?s)<[^>]+>", " ", decoded)
    decoded = html.unescape(decoded)
    return {"url": final_url, "text": _text(decoded, 9000), "truncated": len(decoded) > 9000}

def search_wikipedia(args):
    query = _query(args)
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 5
    })
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"title": x.get("title"), "snippet": _text(re.sub(r"<[^>]+>", " ", x.get("snippet", "")), 500),
         "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(x.get("title", "").replace(" ", "_"))}
        for x in data.get("query", {}).get("search", [])
    ]}

def search_crossref(args):
    query = _query(args)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode({"query": query, "rows": 5, "select": "DOI,title,author,published,container-title,type"})
    raw, _ = _get(url)
    data = json.loads(raw)
    results = []
    for x in data.get("message", {}).get("items", []):
        results.append({
            "title": _text((x.get("title") or [""])[0], 300), "doi": x.get("DOI"),
            "year": ((x.get("published") or {}).get("date-parts") or [[None]])[0][0],
            "authors": [_text(a.get("given", "") + " " + a.get("family", ""), 100) for a in x.get("author", [])[:4]],
            "venue": _text((x.get("container-title") or [""])[0], 180),
            "url": "https://doi.org/" + x["DOI"] if x.get("DOI") else ""
        })
    return {"query": query, "results": results}

def search_europe_pmc(args):
    query = _query(args)
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode({
        "query": query, "format": "json", "pageSize": 5, "resultType": "core"
    })
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"title": _text(x.get("title"), 300), "authors": _text(x.get("authorString"), 200),
         "year": x.get("firstPublicationDate"), "abstract": _text(x.get("abstractText"), 1400),
         "url": ("https://europepmc.org/article/MED/" + x["pmid"]) if x.get("pmid") else
                ("https://europepmc.org/article/PMC/" + x["pmcid"] if x.get("pmcid") else "")}
        for x in data.get("resultList", {}).get("result", [])
    ]}

def _hf_search(args, kind):
    query = _query(args)
    url = "https://huggingface.co/api/" + kind + "?" + urllib.parse.urlencode({"search": query, "limit": 5})
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"id": x.get("id") or x.get("modelId") or x.get("name"),
         "downloads": x.get("downloads"), "likes": x.get("likes"),
         "url": "https://huggingface.co/" + (x.get("id") or x.get("modelId") or x.get("name") or "")}
        for x in data[:5] if isinstance(x, dict)
    ]}

def search_huggingface_models(args):
    return _hf_search(args, "models")

def search_huggingface_datasets(args):
    return _hf_search(args, "datasets")

def _github_headers():
    token = os.getenv("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers

def search_github_repositories(args):
    query = _query(args)
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({"q": query, "per_page": 5, "sort": "stars"})
    raw, _ = _get(url, headers=_github_headers())
    data = json.loads(raw)
    return {"query": query, "results": [
        {"full_name": x.get("full_name"), "description": _text(x.get("description"), 300),
         "stars": x.get("stargazers_count"), "language": x.get("language"),
         "url": x.get("html_url")}
        for x in data.get("items", [])
    ]}

def search_github_code(args):
    query = _query(args)
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        return {"query": query, "error": "GitHub code search needs GITHUB_TOKEN; repository search remains available without it."}
    repo = _text(args.get("repo"), 120)
    search = query + (" repo:" + repo if re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else "")
    url = "https://api.github.com/search/code?" + urllib.parse.urlencode({"q": search, "per_page": 5})
    raw, _ = _get(url, headers=_github_headers())
    data = json.loads(raw)
    return {"query": search, "results": [
        {"name": x.get("name"), "path": x.get("path"), "repository": x.get("repository", {}).get("full_name"),
         "url": x.get("html_url")}
        for x in data.get("items", [])
    ]}


def search_semantic_scholar(args):
    query = _query(args)
    url = "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode({
        "query": query, "limit": 5, "fields": "title,year,authors,abstract,url,externalIds"
    })
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"title": _text(x.get("title"), 300), "year": x.get("year"),
         "authors": [_text(a.get("name"), 100) for a in x.get("authors", [])[:4]],
         "abstract": _text(x.get("abstract"), 1400), "url": x.get("url"),
         "doi": (x.get("externalIds") or {}).get("DOI")}
        for x in data.get("data", [])
    ]}

def search_zenodo(args):
    query = _query(args)
    url = "https://zenodo.org/api/records?" + urllib.parse.urlencode({"q": query, "size": 5})
    raw, _ = _get(url)
    data = json.loads(raw)
    results = []
    for x in data.get("hits", {}).get("hits", []):
        meta = x.get("metadata", {})
        results.append({
            "title": _text(meta.get("title"), 300), "description": _text(meta.get("description"), 900),
            "creators": [_text(a.get("name"), 100) for a in meta.get("creators", [])[:4]],
            "publication_date": meta.get("publication_date"), "doi": meta.get("doi"),
            "url": x.get("links", {}).get("html")
        })
    return {"query": query, "results": results}

def search_stackoverflow(args):
    query = _query(args)
    url = "https://api.stackexchange.com/2.3/search/advanced?" + urllib.parse.urlencode({
        "site": "stackoverflow", "q": query, "pagesize": 5, "order": "desc", "sort": "relevance",
        "filter": "default"
    })
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"title": _text(x.get("title"), 240), "score": x.get("score"),
         "answer_count": x.get("answer_count"), "is_answered": x.get("is_answered"),
         "url": x.get("link")}
        for x in data.get("items", [])
    ], "quota_remaining": data.get("quota_remaining")}

def search_scholarly_papers(args):
    """Attempt the supplied query, then at most two grounded argument fallbacks."""
    from .research import search_papers
    attempts, candidates = [], []
    try:
        candidates.append(_query(args))
    except ValueError as exc:
        attempts.append({"status": "rejected", "reason": str(exc)})
    if isinstance(args, dict):
        for key in ("question", "topic", "search_terms", "keywords", "text", "value"):
            value = args.get(key)
            if value in (None, "", [], {}):
                continue
            try:
                candidate = _normalize_search_query(value)
            except ValueError:
                continue
            if candidate not in candidates:
                candidates.append(candidate)
    # A final salvage pass may recover terms from a malformed JSON-like query string.
    if isinstance(args, dict) and len(candidates) < 3:
        raw = " ".join(str(args.get(key, "")) for key in
                       ("query", "question", "topic", "search_terms", "keywords"))
        try:
            candidate = _normalize_search_query(raw)
            if candidate not in candidates:
                candidates.append(candidate)
        except ValueError:
            pass
    candidates = candidates[:3]
    if not candidates:
        return {"papers": [], "errors": ["Scholarly search abandoned after bounded query recovery found no usable technical terms."],
                "query_terms": [], "search_attempts": attempts}
    for candidate in candidates:
        result = search_papers(candidate, per_source=5)
        attempts.append({"query": candidate, "status": "searched",
                         "paper_count": len(result.get("papers", [])),
                         "errors": result.get("errors", [])[:2]})
        if result.get("papers"):
            result["query_recovery_attempts"] = attempts
            return result
    result["query_recovery_attempts"] = attempts
    return result


def fetch_pdf(args):
    url = _normalize_public_url(args.get("url"))
    _validate_public_https(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"})
    with _OPENER.open(req, timeout=TIMEOUT) as response:
        final_url = response.geturl()
        _validate_public_https(final_url)
        content_type = response.headers.get("Content-Type", "").lower()
        raw = response.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError("PDF exceeds the 8 MB limit.")
    if not raw.startswith(b"%PDF") and "application/pdf" not in content_type:
        raise ValueError("The URL did not return a PDF.")
    try:
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(raw), strict=False)
        page_count = min(len(reader.pages), 20)
        chunks = []
        for page in reader.pages[:page_count]:
            chunks.append(page.extract_text() or "")
        extracted = _text("\n".join(chunks), 24000)
        return {"url": final_url, "pages_read": page_count, "total_pages": len(reader.pages),
                "text": extracted, "truncated": len(reader.pages) > page_count or len(extracted) >= 24000}
    except ImportError as exc:
        raise RuntimeError("PDF extraction dependency pypdf is not installed.") from exc

def fetch_github_file(args):
    repo = _text(args.get("repo"), 120)
    path = _text(args.get("path"), 500).lstrip("/")
    branch = _text(args.get("branch") or "main", 100)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not path or ".." in path.split("/"):
        raise ValueError("Provide a public owner/repository and a safe file path.")
    url = "https://raw.githubusercontent.com/" + repo + "/" + urllib.parse.quote(branch, safe="") + "/" + urllib.parse.quote(path, safe="/")
    raw, final_url = _get(url, max_bytes=500_000)
    return {"repo": repo, "path": path, "url": final_url, "content": raw.decode("utf-8", "replace")[:18000], "truncated": len(raw) > 18000}

def search_github_issues(args):
    query = _query(args)
    repo = _text(args.get("repo"), 120)
    search = query + (" repo:" + repo if re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else "")
    url = "https://api.github.com/search/issues?" + urllib.parse.urlencode({"q": search, "per_page": 5, "sort": "updated"})
    raw, _ = _get(url, headers=_github_headers())
    data = json.loads(raw)
    return {"query": search, "results": [
        {"title": _text(x.get("title"), 240), "state": x.get("state"),
         "comments": x.get("comments"), "url": x.get("html_url"),
         "repository": x.get("repository_url", "").replace("https://api.github.com/repos/", "")}
        for x in data.get("items", [])
    ]}

def search_npm_packages(args):
    query = _query(args)
    url = "https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode({"text": query, "size": 5})
    raw, _ = _get(url)
    data = json.loads(raw)
    return {"query": query, "results": [
        {"name": x.get("package", {}).get("name"), "version": x.get("package", {}).get("version"),
         "description": _text(x.get("package", {}).get("description"), 260),
         "url": x.get("package", {}).get("links", {}).get("npm")}
        for x in data.get("objects", [])
    ]}

TOOL_FUNCTIONS = {
    "web_search": web_search, "fetch_url": fetch_url, "search_wikipedia": search_wikipedia,
    "search_crossref": search_crossref, "search_europe_pmc": search_europe_pmc,
    "search_huggingface_models": search_huggingface_models,
    "search_huggingface_datasets": search_huggingface_datasets,
    "search_github_repositories": search_github_repositories, "search_github_code": search_github_code,
    "search_semantic_scholar": search_semantic_scholar, "search_zenodo": search_zenodo,
    "search_stackoverflow": search_stackoverflow, "search_scholarly_papers": search_scholarly_papers,
    "fetch_pdf": fetch_pdf, "fetch_github_file": fetch_github_file,
    "search_github_issues": search_github_issues, "search_npm_packages": search_npm_packages,
}

def execute_tool_call(call):
    if not isinstance(call, dict):
        raise ValueError("Tool call must be an object.")
    name = str(call.get("name", ""))
    if name not in TOOL_FUNCTIONS:
        raise ValueError("Unknown or unavailable tool: " + name)
    args = call.get("arguments", {})
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be an object.")
    return TOOL_FUNCTIONS[name](args)
