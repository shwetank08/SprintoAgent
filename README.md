# Sprinto Growth Workspace

A local dashboard for lead discovery, qualification, human draft review and feedback.

## Start

On Windows, double-click **Start Dashboard.cmd**. It starts the service and opens your default browser. Keep the command window open while using the dashboard.

Alternatively, install Python 3.10 or newer and run from this directory

```powershell
python server.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and choose **Lead Discovery**. The first launch creates a fictional demo run. No external services are needed for demo mode.

If the browser does not open automatically, copy the URL printed in the command window into Edge or Chrome. The Windows launcher chooses another available port if 8765 is already in use. Opening `index.html` directly does not start the discovery service.

## Live discovery

Copy `.env.example` to `.env` and enter your own `GEMINI_API_KEY` and `HUNTER_API_KEY`. Keep the file local. The service reads it on startup. You can also set these variables in the process environment. `GEMINI_MODEL` is configurable.

Choose **Run Live Discovery** to start a run. Provider calls may use credits. Gemini is required for live extraction and scoring. Hunter is optional, though leads without a resolved contact remain in **Needs Contact**.

The live pipeline

1. Reads TechCrunch RSS and Google News RSS searches for Dealroom and Series A–C SaaS funding.
2. Uses Gemini to select up to 10 distinct companies with source quotes.
3. Resolves domains through Hunter when configured, reads public company pages, and searches Google News RSS for indexed G2, Indeed, Wellfound and Greenhouse references.
4. Scores six weighted signals. Points without a matching source quote are set to zero.
5. Looks up eligible contacts using the role hierarchy and stores the result with its evidence and status.

Indexed third-party references may be incomplete. Sites that require login or do not provide readable public pages are skipped. AI judgments and contact matches require human verification. No live provider calls were verified during development.

## Schedule

Scheduling is off by default: demo runs are started by hand from **Lead Discovery**.

Set `DISCOVERY_MODE=live` in `.env` to opt into scheduled live calls. While the server is running, the scheduler then starts one live run per weekday at or after 08:00 in the server’s local time. Starting the server later on a weekday catches up that day. Restart the server after changing settings. The scheduler does not run while the server is stopped. For unattended operation, run the service under your platform’s process manager.

## Data and review

Discovery runs and lead snapshots are stored in `data/growth.sqlite3`. Select a run to inspect its records and evidence. Import a lead into the existing qualification and draft-review workspace. Imported records and review decisions are stored in browser local storage as separate copies. The workspace starts with ten fictional prospects and no review history, so feedback metrics reflect only your own decisions.

The review inbox is simulated. This project does not send real email or update a CRM or calendar.

## Checks

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
node tests/workspace.test.cjs
```

Python tests cover demo persistence, scheduled-run deduplication, role selection, evidence checks and the live pipeline with mocked providers. The Node checks cover dashboard rendering and review actions.

## Provider references

- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
- [Hunter API reference](https://hunter.io/api-documentation/v2)
