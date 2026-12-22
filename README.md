# Sprinto Outbound Agent

A local workspace for Sprinto's Growth Lead: research and qualify B2B SaaS prospects, review AI-drafted outreach at a human gate, and learn from every correction.

## Start

On Windows, double-click **Start Dashboard.cmd**. The first time, it installs the Python packages and builds the web app (this needs [Node.js](https://nodejs.org) 20 or newer), then starts the server and opens your browser. Keep the command window open while you use it.

Or run it yourself, with Python 3.10+ and Node.js:

```powershell
python -m pip install -r requirements.txt
npm --prefix web install
npm --prefix web run build
python server.py
```

Then open [http://127.0.0.1:8765](http://127.0.0.1:8765). All data is real: there is no demo mode or sample data, so add your keys (below) before the first run. Rebuild with `npm --prefix web run build` after changing anything in `web/`.

### Pages

| Route | Page |
|---|---|
| `/` | Overview: latest-run KPIs, the four pipeline stages, and items that need a person |
| `/review` | Review Queue: the human gate, with keyboard review (`J`/`K` move, `A` approve, `E` edit) and the evidence behind each draft |
| `/prospects` | Prospects: every researched company, sortable and filterable, plus the controls to start a run |
| `/prospects/:id` | One company's stage, ICP score and decision-maker rubrics, the page-by-page research trace, and the cleaned text the scorer read |
| `/learning` | Feedback Loop: disagreement over time, the correction-pair library and a word-level diff of each edit |
| `/replies` | Replies & Booking: each conversation the reply agent handles, its state, the times offered, the booking, the CRM log and every tool attempt |
| `/settings` | The rubrics, ladder, scraping guardrails, integrations and schedule the server actually runs with (read-only) |

### Web app development

The app lives in `web/` (React, TypeScript, Vite, Tailwind CSS, React Router). For live reloading, keep `python server.py` running and start `npm --prefix web run dev`, then open [http://localhost:5173](http://localhost:5173); API calls are proxied to the Python server.

## Live discovery

Copy `.env.example` to `.env` and enter your own `GEMINI_API_KEY` and `HUNTER_API_KEY`. Keep the file local. The service reads it on startup. You can also set these variables in the process environment. `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`, the smallest and fastest Gemini model, which keeps test runs inside the free tier. Up to four companies are researched and scored at once, with Gemini calls spaced about 4.5 seconds apart to stay under the free per-minute limit.

There are two ways to start a run from **Prospects → Run Discovery**, then **Import N Qualified** sends qualified companies to the review queue.

### Monday list

Paste up to 25 company websites into **Monday List**, one per line (full URLs, `www.` and paths are cleaned up), and choose **Research list**. For each website the pipeline

1. Reads the company's own pages with the scraper, and searches Google News for its funding announcements and indexed G2, Indeed, Wellfound and Greenhouse references.
2. Drops it if its site states SOC 2 or ISO 27001 certification.
3. Asks Gemini for the company's own name, the six fit signals and its funding stage, each with a quote that must appear word for word in a source.
4. Drops companies outside Series A–C (seed, Series D or later, public). If the stage cannot be confirmed from a quoted source, the company goes to **Fit Review** marked "Funding stage not confirmed".
5. Looks up a contact with Hunter only for B2B companies scoring 70 or more with a confirmed Series A–C stage, so unconfirmed companies never use Hunter credits.

If none of a company's own pages can be read (blocked, disallowed by `robots.txt`, empty even after rendering, or no website found), it is scored from news alone and always goes to **Fit Review** with the reason, never dropped or qualified automatically: a low score there means missing evidence, not a bad fit. Only a quoted funding stage outside Series A–C still drops it.

### Funding news

**Find from funding news** finds companies instead of being given them. Gemini is required for both kinds of run. Hunter is optional, though leads without a resolved contact remain in **Needs Contact**. Both use provider credits. The news pipeline

1. Reads TechCrunch RSS and Google News RSS searches for Dealroom and Series A–C SaaS funding.
2. Uses Gemini to select up to 10 distinct companies with source quotes.
3. Resolves domains through Hunter when configured, researches each company's public pages with the scraper (below), and searches Google News RSS for indexed G2, Indeed, Wellfound and Greenhouse references. A company whose site says it already holds SOC 2 or ISO 27001 is dropped at this point, before any scoring or contact lookup.
4. Scores six weighted signals. Points without a matching source quote are set to zero.
5. Looks up eligible contacts using the role hierarchy and stores the result with its evidence and status.

Indexed third-party references may be incomplete. Sites that require login or do not provide readable public pages are skipped. AI judgments and contact matches require human verification. Hunter matches companies to domains by name, so a common name can resolve to the wrong company; check the domain before contacting anyone.

## Scoring

**Gemini reads, our rules decide** ([scoring.py](scoring.py)). Following Session 2's rule, "have the model extract facts into named fields, then check them in code", the score is built in two steps:

1. **Facts.** Code reads what a pattern can find reliably, with no model: SSO, SAML, SCIM or audit logs on the pricing page, security or compliance job titles, "working towards SOC 2", a regulated sector, months since the funding article's date, open roles on the job board, and whether the trust page was read. Gemini reads only what needs understanding: who the customers are, whether it is B2B SaaS, and whether it handles personal data. A Gemini fact counts only if its exact quote is found word for word in the page it names.
2. **Points.** A fixed table turns facts into the six Session 2 signals (100 points). Gemini never gives points, so the same pages always give the same score.

| Signal (max) | Fact → points | Read by |
|---|---|---|
| Enterprise buyer pressure (25) | sells to enterprise customers → 15; SSO / audit logs / security reviews offered → 10 | Gemini; code |
| Active compliance intent (25) | security, compliance or GRC role open → 15; preparing its own SOC 2 / ISO 27001 → 10 | code; code (Gemini as fallback) |
| Growth momentum (15) | funded in the last 12 months → 10 (12–18 months → 5); 5+ open roles → 5 | code |
| Certification gap (15) | trust page read with no certification claim → 15; pages read but no trust page → 7 | code |
| Security-sensitive buyers (10) | customers in finance, insurance, healthcare or government → 10; handles personal data → 5 | code; Gemini |
| Cloud-native stack (10) | software delivered over the internet → 10 | Gemini |

70+ qualifies, 40–69 goes to fit review, under 40 is dropped. Already certified, not B2B SaaS, or outside Series A–C ends the assessment before points matter, and only qualified companies use Hunter credits.

Every point is stored as a row: `lead_facts` holds each fact with its value, quote, URL and who read it (`code` or `model`), and `signal_scores` holds each point with its rule. The prospect page shows the same thing, with a "Read by code" or "Read by Gemini" label on every point, and Settings shows the table from the code that runs.

## Scraper

`scraper.py` reads up to six public pages per company, cheapest source first:

1. **Homepage**, then the **trust or security page**. A stated SOC 2 or ISO 27001 certification ends the research ("working toward" and vendor copy are ignored).
2. **Careers page**, and any linked **Greenhouse, Lever or Ashby** board through its public job API, for open-role counts and security or compliance hiring.
3. **Pricing** and **About** pages.

Pages are read by our own scraper, `fetcher.py`, with no paid service. It reads each page's HTML into text and links, says who it is, obeys `robots.txt` and `Crawl-delay`, waits and tries once more when a site is busy (429 or 503), and only talks to public addresses, checked again at every redirect. It does not run JavaScript: a page that shows no text without it is marked **No text without JavaScript** and skipped, and the run says which ones.

The scraper respects `robots.txt`, leaves pages behind bot protection (401, 403, 429) alone, and caches results for seven days in `data/growth.sqlite3`. Each lead's **Pages fetched** list shows what was read and how. To test one site without running discovery:

```powershell
python scraper.py example.com
```

## Schedule

Scheduling is off by default: runs are started by hand from **Prospects**.

Set `DISCOVERY_MODE=live` in `.env` to opt into scheduled live calls. While the server is running, the scheduler then starts one live run per weekday at or after 08:00 in the server’s local time. Starting the server later on a weekday catches up that day. Restart the server after changing settings. The scheduler does not run while the server is stopped. For unattended operation, run the service under your platform’s process manager.

## Data and review

Everything is stored in one SQLite file, `data/growth.sqlite3`: discovery runs and research snapshots, and the review workspace (companies, contacts, drafts, review decisions). Review decisions are the training data for the feedback loop, so they are kept on the server rather than in the browser. A workspace kept in the browser by earlier versions is copied to the server once, the first time the dashboard loads, and the browser copy is kept as a backup under `sprinto-growth-workspace-v3-copied-to-server`.

The full table design is in [docs/reply-agent-design.md](docs/reply-agent-design.md#database-design).

## Reply and booking agent

After you approve a draft, the reply agent ([reply_agent.py](reply_agent.py), built with LangGraph) takes over the conversation. Its design, the five decisions (tools, state, edges, retry table, framework) and the database are written up in **[docs/reply-agent-design.md](docs/reply-agent-design.md)**. Print the graph the code actually builds with `python reply_agent.py`.

- **Tools:** `check_calendar`, `propose_time` (sends email), `book_meeting`, `confirm_meeting` (emails a calendar invite with a video link), `update_crm`. Reading the reply is done by Gemini Flash-Lite.
- **Video link:** every booked call gets its own Jitsi Meet room (free, no account), in the confirmation email, the calendar invite (Location) and the Live page, and stored in `meetings.meeting_link`.
- **Booking rules:** 30-minute calls, weekdays 10:00–18:00 IST, never back to back (30 minutes free on each side), up to 3 times per email, a person takes over after 3 rounds.
- **Fixed recipient (Demo Day rule):** every email and calendar invite goes to `info@dayoneconsulting.in`, set as `RECIPIENT` in [reply_agent.py](reply_agent.py). The contact the research found is only used for the greeting and shown in the dashboard; no real prospect is ever emailed.
- **Safety:** an email is never sent twice for the same step, a time is only booked if it was offered and is still free, and anything the agent cannot handle safely is handed to you on the Replies page.
- **Memory:** LangGraph saves each conversation's state in the same SQLite file, so a thread can wait days for a reply and resume.

Without a mailbox connected, approved emails go to the local **test outbox**, you paste replies in on the Replies page, and the calendar only knows meetings booked here. The CRM is the database itself (Supabase when deployed): companies, contacts, messages, meetings and every CRM event in the `crm_log` table. HubSpot support is built in but optional (below).

### Connect email (Zoho or any provider)

The agent sends through SMTP and reads replies through IMAP, signed in with an **app password**. No developer console is needed.

1. In Zoho Mail, open **Settings → Mail Accounts → IMAP** and turn **IMAP access** on.
2. In your Zoho account security settings, create an **app-specific password** named `Sprinto Agent`.
3. In `.env`, set `MAIL_ADDRESS` to your Zoho address and `MAIL_PASSWORD` to the app password. Zoho accounts on zoho.com (not zoho.in) also set `MAIL_SMTP_HOST=smtp.zoho.com` and `MAIL_IMAP_HOST=imap.zoho.com`.
4. Restart the server. Approvals now send from that address, replies are picked up within about 10 seconds, and a booked call is confirmed by email with a calendar invite (`.ics`) that Google, Outlook and Apple Calendar can add. `python adapters.py` shows the status.

The inbox is opened read-only, so the agent never marks mail as read. Replies are matched to a conversation by their reply headers, or by subject when a mail client drops them. Other providers work the same way: set the two host names to theirs.

### Connect Gmail and Calendar instead

1. In [Google Cloud Console](https://console.cloud.google.com), create a project.
2. Under **APIs & Services → Library**, enable the **Gmail API** and the **Google Calendar API**.
3. Under **Google Auth Platform**, set up the consent screen as **External** and add your own Google account as a **test user**.
4. Under **Clients**, create an **OAuth client** of type **Desktop app**, download its JSON and save it as `data/google_client.json` (the `data/` folder is git-ignored).
5. Run `python adapters.py connect`, sign in and allow access. The token is saved to `data/google_token.json`.
6. Restart the server. Approvals now send from your Gmail, replies are picked up within about 10 seconds (`GMAIL_POLL_SECONDS` in `.env` changes this), and free/busy and bookings use your calendar.

The agent asks only for: sending email, reading mail (to find replies in the threads it started), creating events and reading free/busy times. While the Google app is in **Testing** status, Google expires the sign-in after 7 days: run `python adapters.py connect` again when that happens. `python adapters.py` shows the current status and `python adapters.py disconnect` goes back to the test outbox.

### Connect HubSpot CRM

With `HUBSPOT_ACCESS_TOKEN` set, HubSpot is the CRM and the meeting calendar:

- **Leads:** importing qualified companies creates (or reuses, by domain) the HubSpot company, and creates or updates the contact by email with lead status *New*.
- **Activity:** each sent email and each reply is logged on the contact as an email, other events as notes, and the lead status moves with the conversation (*Attempted to contact*, *Connected*, *Open deal*, *Unqualified*).
- **Meetings:** busy times are the HubSpot meetings already scheduled. Booking a call opens a deal at the *Appointment scheduled* stage and records the meeting linked to the contact, company and deal. The invite still goes out by email.

Setup: in HubSpot, **Settings → Integrations → Private Apps → Create a private app** named `Sprinto Agent`. Under **Scopes** add `crm.objects.contacts.read`, `crm.objects.contacts.write`, `crm.objects.companies.read`, `crm.objects.companies.write`, `crm.objects.deals.read` and `crm.objects.deals.write`. Create it, copy the access token into `.env` as `HUBSPOT_ACCESS_TOKEN` and restart the server. If HubSpot refuses a write, the import still succeeds and the page says what HubSpot said.

## Design

Dark, quiet and data-dense: Inter for text, JetBrains Mono with aligned digits for scores, counts and timestamps, a single indigo accent and tinted status pills. Interaction feedback is limited to 150 ms color transitions; there are no cursor-following effects. Fonts are bundled, so the app makes no outside requests.

## Checks

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
npm --prefix web test
```

Python tests cover run storage, scheduled-run deduplication, role selection, evidence checks, the live pipeline with mocked providers, the review workspace (import, drafting from past corrections, decisions, the one-time browser copy) and the reply agent: every edge in the graph, the slot rules, the retry table, escalation, restart from a checkpoint, and the Gmail and Calendar adapters against stand-in Google services. The web tests cover disagreement scores, weekly grouping, website cleaning and the word diff.

## Provider references

- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
- [Hunter API reference](https://hunter.io/api-documentation/v2)

## Deploy to Vercel (with Supabase)

Vercel serves the React dashboard as static files and runs the Python API as one function (`api/index.py`). Its functions keep no files and nothing runs between requests, so:

- **Database:** set `DATABASE_URL` to a Postgres database. On Supabase: **Connect → Session pooler**, with your database password in place of `[YOUR-PASSWORD]`. Without it the app uses `data/growth.sqlite3` as before.
- **Replies:** the Live page refreshes every 2 seconds, and each refresh checks the inbox if 10 seconds have passed. A lease in the database makes sure only one copy checks at a time. Keep the Live page open while replies are expected.
- **Discovery runs** finish inside the request (Vercel allows 5 minutes) instead of in the background.

Steps:

1. Add `DATABASE_URL` to `.env`, then copy your laptop's data across once: `python migrate.py`.
2. `npx vercel login`, then `npx vercel link` in this folder.
3. Add every setting from `.env` to the Vercel project (Settings → Environment Variables), including `DATABASE_URL` and `HUBSPOT_ACCESS_TOKEN`.
4. `npx vercel --prod`.

To run the tests against Postgres too, set `TEST_DATABASE_URL` to a database they may write to; each test uses its own schema and drops it afterwards.

## Evals

The Session 5 test tables, run against the agent's own code: `evals/cases.json` holds the rows
(does this company match the ICP, what does the reply mean, four tools and four failure modes),
each with its expected behaviour, assertions and severity. `evals/harness.py` feeds each row to the
agent, checks the assertions in code, lets Gemini judge the soft rows, and writes
`evals/reports/latest.md` and `latest.json`, counted by severity.

```
python -m evals            # offline: the model's answers come from the rows, no API calls
python -m evals --live     # Gemini reads the pages and replies itself and judges soft rows (about 20 calls)
python -m evals --table replies
```

Every row runs on a throwaway SQLite database with a fake mailbox, calendar and CRM: nothing is
emailed, booked or written to the real database. The command exits with 1 if a critical row fails.

