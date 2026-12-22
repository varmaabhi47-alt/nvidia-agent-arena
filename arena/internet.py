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
    "finance_quote": "Read a public market quote and instrument metadata for a stock, ETF, index, or crypto symbol. Args: symbol.",
    "finance_price_history": "Read bounded historical daily/weekly/monthly OHLCV data. Args: symbol, optional range=5d|1mo|3mo|6mo|1y|5y, interval=1d|1wk|1mo.",
    "search_financial_news": "Search recent public financial/business news via GDELT. Args: query, optional timespan=1d|7d|30d.",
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
    """Repair common malformed search-query wrappers without inventing a topic."""
    if isinstance(raw, dict):
        raw = raw.get("query") or raw.get("text") or raw.get("value") or raw.get("question") or ""
    query = str(raw or "").strip()
    query = re.sub(r"(?i)^\s*(?:query|search(?: terms?)?|question|topic)\s*[:=]\s*", "", query)
    query = query.strip().strip("\"' ")
    query = re.sub(r"\s+", " ", query)
    query = re.sub(r"^[\s\W_]+|[\s\W_]+$", "", query)
    if len(query) < 3:
        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{2,}", query)
        query = " ".join(tokens)
    if len(query) < 3:
        raise ValueError("Search query is missing or too short after bounded normalization.")
    return query[:240]


def _query(args):
    raw = args.get("query") or args.get("question") or args.get("topic") or args.get("search_terms") or ""
    return _normalize_search_query(raw)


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
    from .research import search_papers
    result = search_papers(_query(args), per_source=5)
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


def _finance_symbol(args):
    raw = args.get("symbol") or args.get("ticker") or ""
    symbol = str(raw).strip().upper()
    if not re.fullmatch(r"\\^?[A-Z0-9][A-Z0-9.^=-]{0,19}", symbol):
        raise ValueError("Provide a valid public ticker symbol, such as AAPL, RELIANCE.NS, ^GSPC, or BTC-USD.")
    return symbol


def _yahoo_chart(symbol, range_value, interval):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(symbol, safe="^") + "?" + urllib.parse.urlencode({
        "range": range_value, "interval": interval, "events": "div,splits"
    })
    raw, final_url = _get(url, headers={"Accept": "application/json"})
    data = json.loads(raw)
    chart = data.get("chart", {})
    if chart.get("error"):
        raise ValueError("Market-data provider returned an error: " + _text(chart["error"], 300))
    results = chart.get("result") or []
    if not results:
        raise ValueError("No market data was returned for " + symbol + ". Check the ticker or provider availability.")
    return results[0], final_url


def finance_quote(args):
    """Read-only public quote snapshot. Provider timestamps are preserved; this is not guaranteed real-time."""
    symbol = _finance_symbol(args)
    result, source_url = _yahoo_chart(symbol, "5d", "1d")
    meta = result.get("meta") or {}
    price = meta.get("regularMarketPrice")
    previous = meta.get("previousClose")
    change = (price - previous) if isinstance(price, (int, float)) and isinstance(previous, (int, float)) else None
    change_pct = (change / previous * 100) if change is not None and previous else None
    return {
        "symbol": meta.get("symbol") or symbol,
        "instrument_type": meta.get("instrumentType"),
        "exchange": meta.get("exchangeName"),
        "currency": meta.get("currency"),
        "price": price,
        "previous_close": previous,
        "change": change,
        "change_percent": round(change_pct, 4) if change_pct is not None else None,
        "provider_timestamp_unix": meta.get("regularMarketTime"),
        "provider_timezone": meta.get("exchangeTimezoneName"),
        "market_data_note": "Yahoo Finance chart endpoint; quote freshness and exchange entitlements vary. Do not describe this as guaranteed real-time data.",
        "source_url": source_url,
    }


def finance_price_history(args):
    """Read bounded historical OHLCV observations; no trading or order placement."""
    symbol = _finance_symbol(args)
    range_value = str(args.get("range") or "1mo").strip().lower()
    interval = str(args.get("interval") or "1d").strip().lower()
    if range_value not in {"5d", "1mo", "3mo", "6mo", "1y", "5y"}:
        raise ValueError("range must be one of 5d, 1mo, 3mo, 6mo, 1y, or 5y.")
    if interval not in {"1d", "1wk", "1mo"}:
        raise ValueError("interval must be 1d, 1wk, or 1mo.")
    result, source_url = _yahoo_chart(symbol, range_value, interval)
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quotes = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quotes.get("close") or []
    opens = quotes.get("open") or []
    highs = quotes.get("high") or []
    lows = quotes.get("low") or []
    volumes = quotes.get("volume") or []
    rows = []
    for index, stamp in enumerate(timestamps):
        def at(values):
            return values[index] if index < len(values) else None
        if at(closes) is None and at(opens) is None:
            continue
        rows.append({
            "timestamp_unix": stamp, "open": at(opens), "high": at(highs),
            "low": at(lows), "close": at(closes), "volume": at(volumes),
        })
    return {
        "symbol": meta.get("symbol") or symbol,
        "currency": meta.get("currency"),
        "exchange_timezone": meta.get("exchangeTimezoneName"),
        "range": range_value,
        "interval": interval,
        "observations": rows[-120:],
        "observations_returned": min(len(rows), 120),
        "observations_available": len(rows),
        "truncated": len(rows) > 120,
        "source_url": source_url,
        "data_note": "Historical provider data; timestamps are Unix seconds. Missing values remain null.",
    }


def search_financial_news(args):
    query = _query(args)
    timespan = str(args.get("timespan") or "7d").strip().lower()
    if timespan not in {"1d", "7d", "30d"}:
        raise ValueError("timespan must be 1d, 7d, or 30d.")
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
        "query": query, "mode": "ArtList", "format": "json",
        "maxrecords": 8, "sort": "HybridRel", "timespan": timespan,
    })
    raw, final_url = _get(url, headers={"Accept": "application/json"})
    data = json.loads(raw)
    articles = []
    for item in data.get("articles", [])[:8]:
        article_url = str(item.get("url") or "")
        if not article_url.startswith("https://"):
            continue
        articles.append({
            "title": _text(item.get("title"), 280),
            "url": article_url,
            "domain": _text(item.get("domain"), 120),
            "published_at": item.get("seendate"),
            "language": item.get("language"),
            "source_country": item.get("sourceCountry"),
        })
    return {
        "query": query, "timespan": timespan, "articles": articles,
        "source_url": final_url,
        "note": "GDELT aggregates public news coverage; headlines are leads, not verified facts. Open and cross-check primary sources.",
    }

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
    "finance_quote": finance_quote, "finance_price_history": finance_price_history,
    "search_financial_news": search_financial_news,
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
