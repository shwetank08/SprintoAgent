"""Read a company's public pages for the Evidence Map.

Cheapest source first: a plain HTTP fetch, then Firecrawl only for pages
that need JavaScript (the plain fetch came back nearly empty), and public
job-board APIs for open roles. Firecrawl needs FIRECRAWL_API_KEY; without it
those pages keep their thin plain-fetch text. robots.txt is respected, pages behind bot
protection are left alone, and every result is cached for a week so a company
researched last week costs nothing this week.

Run directly to test one domain:  python scraper.py example.com
"""
import ipaddress
import json
import os
import socket
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from contextlib import contextmanager
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE_PATH = ROOT / "data" / "growth.sqlite3"
USER_AGENT = "GrowthWorkspace/1.0 (public business research)"
CACHE_DAYS = 7
MAX_PAGES = 6            # page fetches per company, homepage included
THIN_WORDS = 80          # a plain fetch with fewer words probably needs JavaScript
PAGE_CHARS = 5000        # text kept per page (roughly 1,200 tokens)
FIRECRAWL_URL = "https://api.firecrawl.dev/v2/scrape"
FIRECRAWL_GAP = 1.0      # seconds between Firecrawl calls, to stay well under its rate limit
SKIP_TAGS = {"script", "style", "nav", "footer", "noscript", "svg", "template", "iframe", "form"}
METHOD_LABELS = {"plain": "direct", "firecrawl": "Firecrawl", "api": "public API"}


# ---------------------------------------------------------------- fetching

_warn_lock = threading.Lock()


def check_public(url):
    """Refuse URLs whose host resolves to a private, loopback or other internal address.

    A pasted domain or a redirect must not make the scraper read the user's router, NAS or
    cloud metadata service and pass that text on to Gemini or Firecrawl.
    """
    host = urllib.parse.urlsplit(url).hostname or ""
    for *_, address in socket.getaddrinfo(host, None):
        ip = ipaddress.ip_address(address[0].split("%")[0])
        if not ip.is_global:
            raise ValueError(f"refused to fetch {host}: it resolves to an internal address")


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(PublicRedirects)


def http_get(url, headers=None, limit=600_000, timeout=20, body=None):
    """Return (final URL, charset, body bytes); POSTs when body is given. Raises urllib errors."""
    check_public(url)
    request = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with _opener.open(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.geturl(), charset, response.read(limit)


class PageParser(HTMLParser):
    """Collect readable text (minus menus, footers and code) and every link."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        # Links are kept even inside menus and footers: that is where careers and trust links live.
        if tag in ("a", "script", "iframe"):
            self.links.extend(value for name, value in attrs if name in ("href", "src") and value)
        if tag in SKIP_TAGS:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        text = data.strip()
        if text and not self.skip:
            self.parts.append(text)


def html_to_page(html):
    parser = PageParser()
    parser.feed(html)
    seen, parts = set(), []
    for part in parser.parts:          # drop repeated blocks such as duplicated CTAs
        key = part.lower()
        if key not in seen:
            seen.add(key)
            parts.append(part)
    return " ".join(" ".join(parts).split()), parser.links


_firecrawl_lock = threading.Lock()
_firecrawl_last = [0.0]
firecrawl_problem = [None]   # set when Firecrawl is unusable for the rest of a run


def firecrawl(url):
    """Render a JavaScript page through Firecrawl and return (clean text, links).

    Returns None when no key is set or Firecrawl was switched off earlier in the run.
    """
    key = os.environ.get("FIRECRAWL_API_KEY", "")
    if not key or firecrawl_problem[0]:
        return None
    with _firecrawl_lock:
        wait = _firecrawl_last[0] + FIRECRAWL_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _firecrawl_last[0] = time.monotonic()
    request = json.dumps({"url": url, "formats": ["markdown", "links"], "onlyMainContent": True,
                          "blockAds": True, "proxy": "basic", "timeout": 30000}).encode()
    try:
        _, charset, body = http_get(FIRECRAWL_URL, {"Authorization": "Bearer " + key,
                                                    "Content-Type": "application/json"},
                                    limit=2_000_000, timeout=45, body=request)
    except urllib.error.HTTPError as error:
        if error.code in (401, 402, 403):
            # Bad key or credits used up: stop calling it so the run does not fail page after page.
            firecrawl_problem[0] = {401: "Firecrawl rejected the API key.",
                                    402: "Firecrawl credits are used up for this month.",
                                    403: "Firecrawl refused the request."}[error.code]
        raise
    response = json.loads(body.decode(charset, "replace"))
    data = response.get("data") or {}
    if not response.get("success") or (data.get("metadata") or {}).get("statusCode", 200) >= 400:
        raise ValueError("Firecrawl could not read the page.")
    markdown = data.get("markdown") or ""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)   # keep link text, drop URLs
    links = [link for link in data.get("links") or [] if isinstance(link, str)]
    return " ".join(text.split()), links


_robots = {}


def allowed(url):
    """Respect the site's robots.txt for our user agent."""
    parts = urllib.parse.urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rules = urllib.robotparser.RobotFileParser()
        try:
            _, charset, body = http_get(base + "/robots.txt", limit=300_000, timeout=10)
            rules.parse(body.decode(charset, "replace").splitlines())
        except urllib.error.HTTPError as error:
            # Same convention as the standard library: 401/403 means stay out, other errors mean no rules.
            if error.code in (401, 403):
                rules.disallow_all = True
            else:
                rules.allow_all = True
        except (OSError, ValueError):
            rules.allow_all = True
        _robots[base] = rules
    return _robots[base].can_fetch(USER_AGENT, url)


# ---------------------------------------------------------------- cache

@contextmanager
def cache_db():
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(CACHE_PATH, timeout=20)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS page_cache "
                       "(url TEXT PRIMARY KEY, fetched TEXT NOT NULL, payload TEXT NOT NULL)")
            yield db
    finally:
        db.close()


def cached(url):
    with cache_db() as db:
        row = db.execute("SELECT fetched, payload FROM page_cache WHERE url=?", (url,)).fetchone()
    if row and datetime.fromisoformat(row[0]) > datetime.now() - timedelta(days=CACHE_DAYS):
        return json.loads(row[1])
    return None


def remember(url, page):
    with cache_db() as db:
        db.execute("INSERT OR REPLACE INTO page_cache(url, fetched, payload) VALUES(?,?,?)",
                   (url, datetime.now().isoformat(timespec="seconds"), json.dumps(page, ensure_ascii=False)))


NOT_FOUND = re.compile(r"\b(404|page not found|not found|page (?:does not|doesn't|cannot be) (?:exist|found)|"
                       r"no longer (?:exists|available)|oops)\b", re.I)
MIN_WORDS = 8


def not_content(text):
    """True for text that is no evidence at all: almost no words, or a short "not found" screen."""
    words = len(text.split())
    return words < MIN_WORDS or (words < THIN_WORDS and bool(NOT_FOUND.search(text)))


def fetch_page(url):
    """Fetch one page. The result's method is plain, firecrawl, empty, missing, blocked, robots or error."""
    hit = cached(url)
    if hit is not None:
        return {**hit, "cached": True}
    page = {"url": url, "text": "", "links": [], "method": "missing"}
    if not allowed(url):
        page["method"] = "robots"
    else:
        try:
            final, charset, body = http_get(url)
            text, links = html_to_page(body.decode(charset, "replace"))
            page.update(url=final, text=text, links=links, method="plain")
            if len(text.split()) < THIN_WORDS:
                page["thin"] = True           # likely needs JavaScript
                try:
                    rendered = firecrawl(final)
                    if rendered:
                        page["thin"] = False      # Firecrawl tried; cache the outcome either way
                        if len(rendered[0].split()) > len(text.split()):
                            page.update(text=rendered[0], links=links + rendered[1], method="firecrawl")
                        if not_content(page["text"]):
                            # A "page not found" screen served as a normal page, or no words at all.
                            # A short page with real text (e.g. "We are SOC 2 certified.") is kept.
                            page.update(text="", links=[], method="empty")
                except (OSError, ValueError):
                    pass                      # keep the thin plain text
        except urllib.error.HTTPError as error:
            # 401/403/429 is usually bot protection: the owner chose to keep automated traffic out.
            page["method"] = ("missing" if error.code in (404, 410)
                              else "blocked" if error.code in (401, 403, 429) else "error")
            page["retry"] = error.code == 429
        except (OSError, ValueError):
            page["method"] = "error"
    page["text"] = page["text"][:PAGE_CHARS]
    resolved = []
    for link in page["links"]:
        absolute = urllib.parse.urljoin(page["url"], link.strip())
        if absolute.startswith(("http://", "https://")) and absolute not in resolved:
            resolved.append(absolute)
    page["links"] = resolved[:400]
    # Network errors and rate limits (429) are retried next run; so are thin pages, in case a
    # Firecrawl key is added. A 401/403 or robots.txt refusal is the owner's choice and is cached.
    if page["method"] != "error" and not page.get("thin") and not page.get("retry"):
        remember(url, page)
    return {**page, "cached": False}


# ---------------------------------------------------------------- evidence checks

CERT = r"(soc\s?2|soc\s?ii|iso(?:\s?/\s?iec)?\s?27001)"
CERTIFIED_AFTER = re.compile(CERT + r"[^.]{0,60}?\b(certified|certification|compliant|attested|"
                             r"attestation|audited|type\s?(?:2|ii)\s+report)", re.I)
CERTIFIED_BEFORE = re.compile(r"\b(certified|compliant|attested|achieved)\b[^.]{0,40}?" + CERT, re.I)
NOT_YET = re.compile(r"\b(working towards?|in progress|pursuing|preparing for|underway|coming soon|"
                     r"plan(?:s|ning)? to|on track|become|becoming|get|getting|achieve|helps?|"
                     r"automate[sd]?|automating)\b", re.I)


def sentence(text, start, end):
    """The sentence around text[start:end], so a nearby "Get a demo" button can't cancel a claim."""
    left = max(text.rfind(mark, 0, start) for mark in ".!?\n")
    rights = [i for i in (text.find(mark, end) for mark in ".!?\n") if i != -1]
    return text[left + 1:min(rights) if rights else len(text)]


def certification(text):
    """Return a quote if the page says the company already holds SOC 2 or ISO 27001."""
    for pattern in (CERTIFIED_AFTER, CERTIFIED_BEFORE):
        for match in pattern.finditer(text or ""):
            if NOT_YET.search(sentence(text, match.start(), match.end())):
                continue                      # "working toward SOC 2", or a vendor selling it
            start, end = max(0, match.start() - 40), min(len(text), match.end() + 40)
            while start > 0 and not text[start - 1].isspace():
                start -= 1                    # widen to whole words
            while end < len(text) and not text[end].isspace():
                end += 1
            return " ".join(text[start:end].split())
    return None


BOARDS = [
    ("Greenhouse",
     re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)"),
     "https://boards-api.greenhouse.io/v1/boards/{}/jobs", "https://boards.greenhouse.io/{}",
     lambda data: [job.get("title", "") for job in data.get("jobs", [])]),
    ("Lever",
     re.compile(r"jobs\.lever\.co/([A-Za-z0-9_-]+)"),
     "https://api.lever.co/v0/postings/{}?mode=json", "https://jobs.lever.co/{}",
     lambda data: [job.get("text", "") for job in data] if isinstance(data, list) else []),
    ("Ashby",
     re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)"),
     "https://api.ashbyhq.com/posting-api/job-board/{}", "https://jobs.ashbyhq.com/{}",
     lambda data: [job.get("title", "") for job in data.get("jobs", [])]),
]
SECURITY_ROLE = re.compile(r"\b(compliance|security|grc|governance|audit|risk|privacy|trust)\b", re.I)


def job_board(links):
    """Find a Greenhouse, Lever or Ashby board in the links and read its public job API."""
    blob = " ".join(links)
    for name, pattern, api, public, titles in BOARDS:
        for token in dict.fromkeys(pattern.findall(blob)):
            if token.lower() in ("embed", "jobs", "v1"):
                continue
            api_url = api.format(urllib.parse.quote(token))
            hit = cached(api_url)
            if hit is not None:
                return {**hit, "cached": True}
            try:
                data = json.loads(http_get(api_url, {"Accept": "application/json"}, timeout=15)[2])
                roles = [title.strip() for title in titles(data) if isinstance(title, str) and title.strip()]
            except (OSError, ValueError, AttributeError):
                continue
            security = [role for role in roles if SECURITY_ROLE.search(role)]
            text = f"{name} job board lists {len(roles)} open roles: " + "; ".join(roles[:60]) + "."
            if security:
                text += " Security, compliance or risk roles: " + "; ".join(security[:15]) + "."
            page = {"url": public.format(token), "text": text[:PAGE_CHARS], "links": [], "method": "api",
                    "board": name, "open_roles": len(roles), "security_roles": len(security)}
            remember(api_url, page)
            return {**page, "cached": False}
    return None


# ---------------------------------------------------------------- one company

def same_site(links, domain):
    keep = []
    for link in links:
        host = urllib.parse.urlsplit(link).hostname or ""
        if host == domain or host.endswith("." + domain):
            keep.append(link)
    return keep


def candidates(links, words, fallbacks):
    """Pages to try for one question: a matching link from the homepage first, then common paths."""
    found = []
    for link in links:
        parts = urllib.parse.urlsplit(link)
        path, host = parts.path.lower().rstrip("/"), (parts.hostname or "").lower()
        if re.search(r"\.(pdf|png|jpe?g|svg|zip)$", path):
            continue
        if any(re.search(r"(^|/|-)" + word + r"($|/|-)", path) or host.startswith(word + ".") for word in words):
            found.append(link)
    found.sort(key=len)
    return found[:1] + [path for path in fallbacks if not found or not found[0].rstrip("/").endswith(path)]


def research_company(domain, warnings=None):
    """Fetch the Evidence Map pages for one company, cheapest first, within MAX_PAGES.

    Returns docs for scoring, a log of every fetch, the certification quote (if the
    company is already certified, research stops there) and the open-role count.
    """
    warnings = warnings if warnings is not None else []
    base = "https://" + domain
    result = {"docs": [], "log": [], "certified": None, "open_roles": None, "security_roles": None}
    budget = [MAX_PAGES]
    seen = set()

    def get(target, label):
        url = target if target.startswith("http") else base + target
        key = url.split("#")[0].rstrip("/").lower()
        if budget[0] <= 0 or key in seen:
            return None                       # out of budget, or already read under another label
        seen.add(key)
        budget[0] -= 1
        page = fetch_page(url)
        result["log"].append({"url": url, "method": page["method"], "cached": page["cached"],
                              "words": len(page["text"].split()), "needs_js": bool(page.get("thin"))})
        if page["text"]:
            how = METHOD_LABELS.get(page["method"], page["method"]) + (", cached" if page["cached"] else "")
            result["docs"].append({"label": f"{label} ({how})", "url": page["url"], "text": page["text"]})
        return page

    try:
        return _research(domain, base, result, get)
    finally:
        if result.get("unreadable"):
            warnings.append(f"Could not read {domain} ({result['unreadable']}).")
        thin = [entry["url"] for entry in result["log"] if entry.get("needs_js")]
        if thin and not os.environ.get("FIRECRAWL_API_KEY"):
            warnings.append(f"{domain}: {len(thin)} page(s) need JavaScript; set FIRECRAWL_API_KEY to read them.")
        with _warn_lock:                      # two workers can hit this at once
            if firecrawl_problem[0] and firecrawl_problem[0] not in warnings:
                warnings.append(firecrawl_problem[0])


def _research(domain, base, result, get):
    home = get("/", "Homepage")
    if home["method"] in ("blocked", "robots", "missing", "error"):
        result["unreadable"] = home["method"]
        return result
    # A JavaScript-only homepage still lets us try the standard paths below.
    links = same_site(home["links"], domain)

    # 1. Already certified? The trust or security page answers it; a yes ends the assessment.
    trust = None
    for target in candidates(links, ("trust", "security"), ["/trust", "/security"])[:2]:
        trust = get(target, "Trust and security page")
        if trust and trust["text"]:
            break
    result["certified"] = certification(home["text"]) or (certification(trust["text"]) if trust else None)
    if result["certified"]:
        return result

    # 2. Stage and compliance hiring: the careers page, then its public job board.
    careers = None
    for target in candidates(links, ("careers", "jobs", "join-us", "work-with-us", "hiring"), ["/careers"])[:2]:
        careers = get(target, "Careers page")
        if careers and careers["text"]:
            break
    board = job_board(home["links"] + (careers["links"] if careers else []))
    if board:
        result["docs"].append({"label": f"{board['board']} open roles (public API)", "url": board["url"],
                               "text": board["text"]})
        result["log"].append({"url": board["url"], "method": "api", "cached": board["cached"],
                              "words": len(board["text"].split())})
        result["open_roles"], result["security_roles"] = board["open_roles"], board["security_roles"]

    # 3. Enterprise tier on pricing, then who buys it.
    for words, fallback, label in ((("pricing", "plans"), "/pricing", "Pricing page"),
                                   (("about", "company", "about-us"), "/about", "About page")):
        for target in candidates(links, words, [fallback])[:2]:
            if get(target, label) is not None:   # None: already read, e.g. /company/careers
                break
    return result


if __name__ == "__main__":
    import sys
    from discovery import load_env

    load_env()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
    if len(sys.argv) != 2:
        sys.exit("Usage: python scraper.py example.com")
    notes = []
    research = research_company(sys.argv[1].lower().strip(), notes)
    for entry in research["log"]:
        print(f"{entry['method']:8} {'cached ' if entry['cached'] else '       '}{entry['words']:5} words  {entry['url']}")
    print("Already certified:", research["certified"] or "no")
    print("Open roles:", research["open_roles"], "| security/compliance roles:", research["security_roles"])
    for note in notes:
        print("Note:", note)
