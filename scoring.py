"""Fit scoring: Gemini reads, our rules decide.

The deck's rule (Session 2): have the model extract facts into named fields, then check them in code.
So the score is built in two steps:

1. Facts. Code reads what a pattern can find reliably: SSO or audit logs on the pricing page, compliance
   job titles, "working towards SOC 2", a regulated sector, months since funding, open roles and whether the
   trust page was read. Gemini reads only what needs understanding (who the customers are, whether it is
   SaaS, whether it handles personal data), and each of its facts counts only if its exact quote is found
   in the page it names.
2. Points. The fixed table below turns facts into the six Session 2 signals (100 points). The model never
   gives points, so the same pages always give the same score, and every point names its fact, quote and rule.
"""
import re
from datetime import date

SIGNALS = [
    ("Enterprise buyer pressure", 25), ("Active compliance intent", 25),
    ("Growth momentum", 15), ("Certification gap", 15),
    ("Security-sensitive buyers", 10), ("Cloud-native stack", 10),
]
QUALIFY, REVIEW = 70, 40          # 70+ qualify, 40-69 review, under 40 drop (Session 2, rubric 2)

# Every fact the rules use: what it means, and who reads it.
FACTS = {
    "enterprise_customers": ("model", "sells to enterprise or large customers, or names them"),
    "enterprise_controls": ("code", "offers SSO, SAML, SCIM, audit logs, role-based access, security reviews or a DPA"),
    "compliance_hiring": ("code", "has an open security, compliance, GRC, privacy or audit role"),
    "audit_in_progress": ("code or model", "says it is working towards or preparing for its own SOC 2 or ISO 27001"),
    "months_since_funding": ("code", "months since the dated funding announcement"),
    "open_roles": ("code", "open roles on its public job board"),
    "pages_read": ("code", "its own website was read"),
    "trust_page_read": ("code", "its trust or security page was read and claims no certification"),
    "regulated_sector": ("code", "its customers are in finance, insurance, healthcare or government"),
    "personal_data": ("model", "it handles its customers' employee or end-customer personal data"),
    "saas": ("model", "its product is subscription software delivered over the internet"),
    "b2b": ("model", "it sells to businesses"),
}
MODEL_FACTS = ["b2b", "saas", "enterprise_customers", "personal_data", "audit_in_progress"]

# The points table: (fact, points, rule shown with the score, test on the fact's value).
# Within a signal, rules are applied in order and stop at the signal's maximum.
YES = bool
RULES = {
    "Enterprise buyer pressure": [
        ("enterprise_customers", 15, "Sells to enterprise customers", YES),
        ("enterprise_controls", 10, "Enterprise security controls offered (SSO, audit logs, security reviews)", YES),
    ],
    "Active compliance intent": [
        ("compliance_hiring", 15, "Hiring for security, compliance or GRC", YES),
        ("audit_in_progress", 10, "Preparing for its own SOC 2 or ISO 27001", YES),
    ],
    "Growth momentum": [
        ("months_since_funding", 10, "Funded in the last 12 months", lambda m: m is not None and m <= 12),
        ("months_since_funding", 5, "Funded 12 to 18 months ago", lambda m: m is not None and 12 < m <= 18),
        ("open_roles", 5, "Five or more open roles", lambda n: n is not None and n >= 5),
    ],
    "Certification gap": [
        ("trust_page_read", 15, "Trust or security page read: no SOC 2 or ISO 27001 claim", YES),
        ("pages_read", 7, "No certification claim on the pages read, but no trust page to confirm it", YES),
    ],
    "Security-sensitive buyers": [
        ("regulated_sector", 10, "Customers in a regulated sector (finance, insurance, healthcare, government)", YES),
        ("personal_data", 5, "Handles customers' personal data", YES),
    ],
    "Cloud-native stack": [
        ("saas", 10, "Software delivered over the internet (SaaS, cloud platform or API)", YES),
    ],
}


# Company size (Session 5, slides 15-16): Sprinto's band is 50-200 people. Just outside it is close enough
# (accepted, and the evidence says so); far outside is not a lead. Unknown size (0) changes nothing.
SIZE_BAND = (50, 200)
SIZE_LIMITS = (25, 250)


def size_fit(size):
    if not size:
        return "unknown"
    if SIZE_BAND[0] <= size <= SIZE_BAND[1]:
        return "within"
    return "near" if SIZE_LIMITS[0] <= size <= SIZE_LIMITS[1] else "outside"


def band(score):
    return "qualify" if score >= QUALIFY else "review" if score >= REVIEW else "drop"


def score(facts):
    """Points per signal (in SIGNALS order) and one evidence row per rule that earned points."""
    points, evidence = [], []
    for signal, maximum in SIGNALS:
        earned = 0
        for fact, worth, rule, test in RULES[signal]:
            found = facts.get(fact) or {}
            if earned >= maximum or not test(found.get("value")):
                continue
            gained = min(worth, maximum - earned)
            earned += gained
            evidence.append({"signal": signal, "points": gained, "max": maximum, "fact": fact, "rule": rule,
                             "reason": rule, "quote": found.get("quote", ""), "url": found.get("url", ""),
                             "by": found.get("by", "code"), "computed": found.get("by", "code") == "code"})
        points.append(earned)
    return points, evidence


# ------------------------------------------------------------------ facts read by code

CERT = r"(?:soc\s?2|soc\s?ii|iso(?:\s?/\s?iec)?\s?27001)"
CONTROLS = re.compile(r"\b(saml|sso|single sign-on|scim|audit logs?|role-based access|rbac|"
                      r"security reviews?|security questionnaires?|data processing agreement|dpa)\b", re.I)
PREPARING = re.compile(r"\b(working towards?|preparing for|in progress|pursuing|underway|on track|"
                       r"currently undergoing|undergoing|plan(?:s|ning)? to (?:achieve|obtain|get|complete))\b", re.I)
SELLING = re.compile(r"\b(help(?:s|ing)?|customers|clients|automate[sd]?|automating)\b", re.I)
COMPLIANCE_TITLE = re.compile(
    r"\b(?:grc|compliance|security|privacy|audit|risk)\s+(?:manager|engineer|analyst|lead|officer|specialist|"
    r"director|architect|counsel)\b|\b(?:ciso|head of (?:security|compliance)|chief information security officer)\b",
    re.I)
SECTOR = re.compile(r"\b(fintech|banks?|banking|financial (?:services|institutions)|lenders?|insurers?|insurance|"
                    r"insurtech|healthcare|health systems?|hospitals?|clinics?|patients?|hipaa|government|"
                    r"public sector|federal agencies)\b", re.I)
PUBLISHED = re.compile(r"Published (\d{4}-\d{2}-\d{2})")


def sentences(text):
    for part in re.split(r"(?<=[.!?;])\s+|\n+", text or ""):
        part = " ".join(part.split())
        if part:
            yield part[:300]


def first_sentence(docs, pattern, reject=None):
    for doc in docs:
        for line in sentences(doc["text"]):
            if pattern.search(line) and not (reject and reject.search(line)):
                return {"value": True, "quote": line, "url": doc["url"], "by": "code"}
    return {"value": False, "quote": "", "url": "", "by": "code"}


def months_between(start, today):
    return (today.year - start.year) * 12 + today.month - start.month - (today.day < start.day)


def code_facts(docs, research, funding_doc=None, today=None):
    """Facts read from the company's own pages and its funding article, with no model involved."""
    today = date.fromisoformat(today) if isinstance(today, str) else today or date.today()
    labelled = lambda prefix: [d for d in docs if d["label"].startswith(prefix)]
    pricing_first = labelled("Pricing page") + [d for d in docs if not d["label"].startswith("Pricing page")]
    facts = {
        "pages_read": {"value": bool(docs), "quote": "", "url": docs[0]["url"] if docs else "", "by": "code"},
        "enterprise_controls": first_sentence(pricing_first, CONTROLS),
        "audit_in_progress": next(
            (f for f in (first_sentence([d], re.compile(CERT, re.I)) for d in docs)
             if f["value"] and PREPARING.search(f["quote"]) and not SELLING.search(f["quote"])),
            first_sentence([], CONTROLS)),
        "regulated_sector": first_sentence(docs, SECTOR),
        "compliance_hiring": first_sentence(labelled("Careers page") + labelled("Greenhouse") + labelled("Lever")
                                            + labelled("Ashby"), COMPLIANCE_TITLE),
    }
    trust = labelled("Trust and security page")
    facts["trust_page_read"] = {"value": bool(trust), "quote": "", "url": trust[0]["url"] if trust else "", "by": "code"}
    roles = research.get("open_roles")
    board = next((d for d in docs if "open roles" in d["label"]), None)
    facts["open_roles"] = {"value": roles, "quote": f"{roles} open roles on its job board" if roles else "",
                           "url": board["url"] if board else "", "by": "code"}
    if not facts["compliance_hiring"]["value"] and research.get("security_roles"):
        titles = "; ".join(research.get("security_titles") or [])
        facts["compliance_hiring"] = {"value": True, "by": "code", "url": board["url"] if board else "",
                                      "quote": f"Open security or compliance roles: {titles}" if titles else
                                      f"{research['security_roles']} open security or compliance roles"}
    months, quote, url = None, "", ""
    match = PUBLISHED.search(funding_doc["text"]) if funding_doc else None
    if match:
        months = max(0, months_between(date.fromisoformat(match.group(1)), today))
        quote, url = next(sentences(funding_doc["text"][match.end():]), ""), funding_doc["url"]
    facts["months_since_funding"] = {"value": months, "quote": quote, "url": url, "by": "code"}
    return facts


# ------------------------------------------------------------------ facts read by the model

def grounded(quote, docs, index):
    return (isinstance(index, int) and 0 <= index < len(docs)
            and isinstance(quote, str) and len(quote.strip()) >= 12
            and " ".join(quote.lower().split()) in " ".join(docs[index]["text"].lower().split()))


def locate(quote, docs, index):
    """The source that holds the quote (the model's index can be off). None if no source has it."""
    if grounded(quote, docs, index):
        return index
    return next((i for i in range(len(docs)) if grounded(quote, docs, i)), None)


MODEL_FACT_SCHEMA = {"type": "object", "properties": {
    "value": {"type": "boolean"}, "source_index": {"type": "integer"}, "quote": {"type": "string"},
}, "required": ["value", "source_index", "quote"]}


# What counts for each fact Gemini reads, with the kind of sentence that proves it.
MODEL_GUIDE = {
    "b2b": "it sells to businesses or organisations (companies, teams, banks, clinics, doctors' offices, "
           "hospitals, governments), not to consumers. Proof: a customer type, a customer count such as "
           "\"trusted by 700 practices\", or \"for teams\".",
    "saas": "its product is software customers use over the internet: a platform, app, dashboard, API, "
            "AI tool or cloud service, usually on a subscription. Proof: a sentence describing the product as "
            "software or a platform. Hardware, consulting, agencies, outsourced services and marketplaces are false.",
    "enterprise_customers": "it sells to large organisations: enterprises, banks, insurers, hospitals or "
                            "health systems, governments, Fortune 500 companies, or names well-known large "
                            "customers, or says \"trusted by\" large organisations or offers an enterprise plan.",
    "personal_data": "its product stores or processes personal data of people: patients, employees, "
                     "customers' end users, payroll, health records, identity or financial account data.",
    "audit_in_progress": "it says it is working towards, preparing for or undergoing its OWN SOC 2 or ISO 27001 "
                         "audit. Helping customers with their compliance does not count.",
}


def model_prompt():
    return ("Read every source before answering. For each fact, value true when any source shows it, with "
            "the exact quote copied word for word from that source and its source_index. Use false with an "
            "empty quote only when no source shows it.\n"
            + "\n".join(f"- {name}: {MODEL_GUIDE[name]}" for name in MODEL_FACTS))


def model_facts(result, sources):
    """The model's facts, each kept only if its quote is really in one of the sources."""
    facts = {}
    for name in MODEL_FACTS:
        item = result.get(name) if isinstance(result.get(name), dict) else {}
        index = locate(item.get("quote"), sources, item.get("source_index")) if item.get("value") is True else None
        facts[name] = ({"value": True, "quote": " ".join(item["quote"].split()), "url": sources[index]["url"],
                        "by": "model"} if index is not None else
                       {"value": False, "quote": "", "url": "", "by": "model"})
    return facts


def merge(code, model):
    """Code's facts first; the model fills a fact only where code found nothing."""
    facts = dict(model)
    for name, fact in code.items():
        if fact["value"] or name not in facts or not facts[name]["value"]:
            facts[name] = fact
    return facts
