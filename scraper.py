"""Read a company's public pages for the Evidence Map.

Pages are read by our own scraper (fetcher.py): it says who it is, obeys robots.txt and
Crawl-delay, only talks to public addresses (at every redirect) and does not run JavaScript.
Open roles come from public job-board APIs. Pages behind bot protection are left alone, and
every result is cached for a week so a company researched last week costs nothing this week.

Run directly to test one domain:  python scraper.py example.com
"""
import ipaddress
import json
import socket
import re
import db as db_layer
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import httpx

import fetcher

ROOT = Path(__file__).resolve().parent
CACHE_PATH = ROOT / "data" / "growth.sqlite3"
USER_AGENT = "GrowthWorkspace/1.0 (public business research)"
CACHE_DAYS = 7
MAX_PAGES = 6            # page fetches per company, homepage included
THIN_WORDS = 80          # under this, a page saying "not found" is a not-found screen
PAGE_CHARS = 5000        # text kept per page (roughly 1,200 tokens)
METHOD_LABELS = {"plain": "direct", "api": "public API"}


# ---------------------------------------------------------------- fetching



def check_public(url):
    """Refuse URLs whose host resolves to a private, loopback or other internal address.

    A pasted domain or a redirect must not make the scraper read the user's router, NAS or
    cloud metadata service and pass that text on to Gemini.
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


reader = fetcher.Scraper(httpx.Client(), USER_AGENT)   # our own scraper, shared by every worker

# Our scraper's outcome -> this module's method names (shown in the run log and the UI).
OUTCOME_METHOD = {"ok": "plain", "notFound": "missing", "blocked": "blocked", "noText": "empty",
                  "noAnswer": "error", "other": "error"}


# ---------------------------------------------------------------- cache

@contextmanager
def cache_db():
    with db_layer.open_db(CACHE_PATH) as db:
        db.execute("CREATE TABLE IF NOT EXISTS page_cache "
                   "(url TEXT PRIMARY KEY, fetched TEXT NOT NULL, payload TEXT NOT NULL)")
        yield db


def cached(url):
    with cache_db() as db:
        row = db.execute("SELECT fetched, payload FROM page_cache WHERE url=?", (url,)).fetchone()
    if row and datetime.fromisoformat(row[0]) > datetime.now() - timedelta(days=CACHE_DAYS):
        return json.loads(row[1])
    return None


def remember(url, page):
    with cache_db() as db:
        db.execute("INSERT INTO page_cache(url, fetched, payload) VALUES(?,?,?) "
                   "ON CONFLICT(url) DO UPDATE SET fetched=excluded.fetched, payload=excluded.payload",
                   (url, datetime.now().isoformat(timespec="seconds"), json.dumps(page, ensure_ascii=False)))


NOT_FOUND = re.compile(r"\b(404|page not found|not found|page (?:does not|doesn't|cannot be) (?:exist|found)|"
                       r"no longer (?:exists|available)|oops)\b", re.I)
MIN_WORDS = 8


def not_content(text):
    """True for text that is no evidence at all: almost no words, or a short "not found" screen."""
    words = len(text.split())
    return words < MIN_WORDS or (words < THIN_WORDS and bool(NOT_FOUND.search(text)))


def fetch_page(url):
    """Read one page with our own scraper. The result's method is plain, empty, missing, blocked, robots or error."""
    hit = cached(url)
    if hit is not None:
        return {**hit, "cached": True}
    read = reader.scrape(url)
    method = "robots" if "robots.txt" in read["error"] else OUTCOME_METHOD[fetcher.outcome(read)]
    text = " ".join(re.sub(r"^(#+|-) ", "", line) for line in read["markdown"].splitlines())
    text = " ".join(text.split())
    if method == "plain" and not_content(text):
        method = "empty"      # a "page not found" screen served as a normal page; a short real page is kept
    page = {"url": read["url"], "text": text[:PAGE_CHARS] if method == "plain" else "",
            "links": read["links"][:400] if method == "plain" else [], "method": method}
    # Network errors and rate limits (429) are retried next run. A 401/403 or robots.txt refusal
    # is the owner's choice, and an empty page stays empty, so those are cached.
    if method != "error" and read["status"] != 429:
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


# (name, link pattern, public API, public page, titles from the API's JSON, may be tried by the company's name)
BOARDS = [
    ("Greenhouse",
     re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)"),
     "https://boards-api.greenhouse.io/v1/boards/{}/jobs", "https://boards.greenhouse.io/{}",
     lambda data: [job.get("title", "") for job in data.get("jobs", [])], True),
    ("Lever",
     re.compile(r"jobs\.lever\.co/([A-Za-z0-9_-]+)"),
     "https://api.lever.co/v0/postings/{}?mode=json", "https://jobs.lever.co/{}",
     lambda data: [job.get("text", "") for job in data] if isinstance(data, list) else [], True),
    ("Ashby",
     re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)"),
     "https://api.ashbyhq.com/posting-api/job-board/{}", "https://jobs.ashbyhq.com/{}",
     lambda data: [job.get("title", "") for job in data.get("jobs", [])], True),
    ("Workable",
     re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)"),
     "https://apply.workable.com/api/v1/widget/accounts/{}", "https://apply.workable.com/{}",
     lambda data: [job.get("title", "") for job in data.get("jobs", [])], False),
    ("Recruitee",
     re.compile(r"([A-Za-z0-9-]+)\.recruitee\.com"),
     "https://{}.recruitee.com/api/offers/", "https://{}.recruitee.com",
     lambda data: [job.get("title", "") for job in data.get("offers", [])], False),
]
SECURITY_ROLE = re.compile(r"\b(compliance|security|grc|governance|audit|risk|privacy|trust)\b", re.I)


def read_board(name, api, public, titles, token, guessed=False):
    """One board's public job API: the roles it lists, or None if it cannot be read."""
    api_url = api.format(urllib.parse.quote(token))
    hit = cached(api_url)
    if hit is not None:
        return {**hit, "cached": True}
    try:
        data = json.loads(http_get(api_url, {"Accept": "application/json"}, timeout=15)[2])
        roles = [title.strip() for title in titles(data) if isinstance(title, str) and title.strip()]
    except (OSError, ValueError, AttributeError):
        return None
    if guessed and not roles:
        return None                       # an empty board under a guessed name says nothing
    security = [role for role in roles if SECURITY_ROLE.search(role)]
    text = f"{name} job board lists {len(roles)} open roles: " + "; ".join(roles[:60]) + "."
    if security:
        text += " Security, compliance or risk roles: " + "; ".join(security[:15]) + "."
    page = {"url": public.format(token), "text": text[:PAGE_CHARS], "links": [], "method": "api",
            "board": name, "open_roles": len(roles), "security_roles": len(security),
            "security_titles": security[:10], "guessed": guessed}
    remember(api_url, page)
    return {**page, "cached": False}


def job_board(links, name_guess=None):
    """Find a Greenhouse, Lever, Ashby, Workable or Recruitee board in the links and read its public
    job API. With no board linked, try the company's own name on the boards that allow it."""
    blob = " ".join(links)
    for name, pattern, api, public, titles, _ in BOARDS:
        for token in dict.fromkeys(pattern.findall(blob)):
            if token.lower() in ("embed", "jobs", "v1", "www", "api"):
                continue
            board = read_board(name, api, public, titles, token)
            if board:
                return board
    if name_guess:
        for name, _, api, public, titles, guessable in BOARDS:
            if guessable:
                board = read_board(name, api, public, titles, name_guess, guessed=True)
                if board:
                    return board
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
    company is already certified; research goes on, since it is still a lead) and the open-role count.
    """
    warnings = warnings if warnings is not None else []
    base = "https://" + domain
    result = {"docs": [], "log": [], "certified": None, "open_roles": None, "security_roles": None,
              "security_titles": []}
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
                              "words": len(page["text"].split()), "needs_js": page["method"] == "empty"})
        if page["text"]:
            how = METHOD_LABELS.get(page["method"], page["method"]) + (", cached" if page["cached"] else "")
            result["docs"].append({"label": f"{label} ({how})", "url": page["url"], "text": page["text"]})
        return page

    try:
        return _research(domain, base, result, get)
    finally:
        if result.get("unreadable"):
            warnings.append(f"Could not read {domain} ({result['unreadable']}).")
        empty = [entry["url"] for entry in result["log"] if entry.get("needs_js")]
        if empty:
            warnings.append(f"{domain}: {len(empty)} page(s) show no text without JavaScript, so they were skipped.")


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
    # Certified companies are still leads (pitched on staying compliant), so research goes on.
    result["certified"] = certification(home["text"]) or (certification(trust["text"]) if trust else None)

    # 2. Stage and compliance hiring: the careers page, then its public job board.
    careers = None
    for target in candidates(links, ("careers", "jobs", "join-us", "work-with-us", "hiring"), ["/careers"])[:2]:
        careers = get(target, "Careers page")
        if careers and careers["text"]:
            break
    board = job_board(home["links"] + (careers["links"] if careers else []), name_guess=domain.split(".")[0])
    if board:
        how = "public API, found by its name" if board.get("guessed") else "public API"
        result["docs"].append({"label": f"{board['board']} open roles ({how})", "url": board["url"],
                               "text": board["text"]})
        result["log"].append({"url": board["url"], "method": "api", "cached": board["cached"],
                              "words": len(board["text"].split())})
        result["open_roles"], result["security_roles"] = board["open_roles"], board["security_roles"]
        result["security_titles"] = board.get("security_titles", [])   # cached boards before this have none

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
