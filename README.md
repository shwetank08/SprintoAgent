# Sprinto Growth Workspace

A local dashboard for lead discovery, qualification, human draft review and feedback.

## Start

On Windows, double-click **Start Dashboard.cmd**. It starts the service and opens your default browser. Keep the command window open while using the dashboard.

Alternatively, install Python 3.10 or newer and run from this directory

```powershell
python server.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and choose **Lead Discovery**. All data is real: there is no demo mode or sample data, so add your keys (below) before the first run.

If the browser does not open automatically, copy the URL printed in the command window into Edge or Chrome. The Windows launcher chooses another available port if 8765 is already in use. Opening `index.html` directly does not start the discovery service.

## Live discovery

Copy `.env.example` to `.env` and enter your own `GEMINI_API_KEY` and `HUNTER_API_KEY`. Keep the file local. The service reads it on startup. You can also set these variables in the process environment. `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`, the smallest and fastest Gemini model, which keeps test runs inside the free tier. Up to four companies are researched and scored at once, with Gemini calls spaced about 4.5 seconds apart to stay under the free per-minute limit.

There are two ways to start a run from **Lead Discovery**, then **Import N qualified** sends a run's qualified leads to the review queue.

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

Gemini scores six signals against a written rubric in `discovery.py` (`RUBRIC`). Each signal has fixed tiers, for example 25, 10 or 0 for enterprise buyer pressure, and needs a verbatim quote plus a one-line reason. Code then enforces the rules rather than trusting the model:

- Points without a quote found word for word in a source are set to zero, and any other number is rounded down to the nearest allowed tier.
- **Certification gap** is not scored by the model: it is 15 when the company's trust or security page was read and makes no SOC 2 or ISO 27001 claim, 7 when other pages were read but no such page exists, and 0 when nothing was read.
- A company is dropped as already certified when its site uses certification wording, or when Gemini quotes a SOC 2 or ISO 27001 badge or listing from a source.
- Only B2B SaaS companies can qualify. Hardware, services and consumer products are dropped as "Not SaaS", and never use Hunter credits.

Each lead's details show the points, quote and reason for every signal, so the reviewer can check the score.

## Scraper

`scraper.py` reads up to six public pages per company, cheapest source first:

1. **Homepage**, then the **trust or security page**. A stated SOC 2 or ISO 27001 certification ends the research ("working toward" and vendor copy are ignored).
2. **Careers page**, and any linked **Greenhouse, Lever or Ashby** board through its public job API, for open-role counts and security or compliance hiring.
3. **Pricing** and **About** pages.

Each page is fetched directly first. Only pages that come back nearly empty, because they need JavaScript, go to [Firecrawl](https://www.firecrawl.dev), which needs `FIRECRAWL_API_KEY` in `.env`. Without a key those pages keep their thin text and the run notes which ones were skipped. If Firecrawl rejects the key or the monthly credits run out, it is switched off for the rest of the run.

The scraper respects `robots.txt`, leaves pages behind bot protection (401, 403, 429) alone, and caches results for seven days in `data/growth.sqlite3`. Each lead's **Pages fetched** list shows what was read and how. To test one site without running discovery:

```powershell
python scraper.py example.com
```

## Schedule

Scheduling is off by default: runs are started by hand from **Lead Discovery**.

Set `DISCOVERY_MODE=live` in `.env` to opt into scheduled live calls. While the server is running, the scheduler then starts one live run per weekday at or after 08:00 in the server’s local time. Starting the server later on a weekday catches up that day. Restart the server after changing settings. The scheduler does not run while the server is stopped. For unattended operation, run the service under your platform’s process manager.

## Data and review

Discovery runs and lead snapshots are stored in `data/growth.sqlite3`. Select a run to inspect its records and evidence. Import a lead into the existing qualification and draft-review workspace. Imported records and review decisions are stored in browser local storage as separate copies. The workspace starts empty and fills only with leads you import, so every company, contact and feedback metric comes from real runs and your own decisions.

Sending is not connected yet: approved drafts go to the local **Test Inbox**, not to real recipients. This project does not send email or update a CRM or calendar.

## Motion

`motion.js` uses [GSAP](https://gsap.com) 3.15.1, served locally from `vendor/gsap.min.js` (no CDN; GSAP's standard no-charge license). It animates page entrances, counters, score bars, dialogs, the toast, newly arrived discovery rows, a progress bar while a run is going, and the springy cursor glow and button release. `fx.js` keeps the cursor lighting and card tilt. Nothing moves when the system asks for reduced motion, and if GSAP fails to load the simpler CSS animations in `styles.css` are used instead.

## Checks

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
node tests/workspace.test.cjs
```

Python tests cover run storage, removal of old demo runs, scheduled-run deduplication, role selection, evidence checks and the live pipeline with mocked providers. The Node checks cover dashboard rendering and review actions.

## Provider references

- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
- [Hunter API reference](https://hunter.io/api-documentation/v2)
