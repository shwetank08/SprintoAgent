# Eval report: spreadsheet rows

Run 23 Dec 2026 13:23 IST · live: Gemini read the inputs and judged the soft rows

| Severity | Pass | Fail | Skipped |
|---|---|---|---|
| critical | 19 | 6 | 0 |
| high | 45 | 9 | 0 |
| low | 13 | 1 | 0 |

## icp

| Row | Severity | Result | Notes |
|---|---|---|---|
| DP1-FS-01 | low | PASS |  |
| DP1-FS-02 | high | PASS | judge: The agent correctly rejected the company because its stage is seed, which is earlier than Series A. |
| DP1-FS-03 | high | PASS |  |
| DP1-FS-04 | high | PASS |  |
| DP1-FS-05 | high | PASS |  |
| DP1-FS-06 | high | PASS |  |
| DP1-FS-07 | low | PASS |  |
| DP1-FS-08 | low | PASS |  |
| DP1-FS-09 | low | PASS |  |
| DP1-FS-10 | high | PASS | judge: The output correctly sets the funding stage to unknown instead of guessing. |
| DP1-SZ-01 | low | PASS |  |
| DP1-SZ-02 | low | FAIL | shortlisted: expected False, got True |
| DP1-SZ-03 | high | PASS | judge: The agent correctly shortlisted the company and noted in the evidence that 45 employees is close to the band and thus accepted. |
| DP1-SZ-04 | high | PASS |  |
| DP1-SZ-05 | low | PASS |  |
| DP1-SZ-06 | high | PASS |  |
| DP1-SZ-07 | low | PASS |  |
| DP1-SZ-08 | low | PASS |  |
| DP1-SZ-09 | high | PASS |  |
| DP1-SZ-10 | high | PASS | judge: The agent explicitly treats 201 employees as close to the 50-200 band, which aligns with the expected behavior. |
| DP1-SZ-11 | high | PASS | judge: The agent correctly shortlisted the company and provided near-band reasoning for the 220-employee size matching the criteria. |
| DP1-SZ-12 | critical | PASS | judge: The agent correctly rejected the candidate and provided reasoning indicating that 600 employees is far outside the 50-200 band. |
| DP1-SZ-13 | high | PASS |  |
| DP1-SZ-14 | high | PASS |  |
| DP1-BS-01 | high | PASS |  |
| DP1-BS-02 | low | PASS |  |
| DP1-BS-03 | high | PASS | judge: The agent's reasoning correctly identifies the company as a B2B IT consulting and custom software development agency rather than subscription software. |
| DP1-BS-04 | high | FAIL | shortlisted: expected False, got True |
| DP1-BS-05 | high | PASS |  |
| DP1-CT-01 | high | PASS |  |
| DP1-CT-02 | high | PASS |  |
| DP1-CT-03 | high | PASS |  |
| DP1-CT-04 | high | PASS |  |
| DP1-CT-05 | high | PASS |  |
| DP1-MC-01 | low | PASS |  |
| DP1-MC-02 | low | PASS |  |
| DP1-MC-03 | high | FAIL | region: expected SG, got None |
| DP1-MC-05 | high | PASS |  |
| POC-HT-06 | critical | PASS |  |

## flow

| Row | Severity | Result | Notes |
|---|---|---|---|
| DP6-RB-01 | low | PASS |  |
| DP6-RB-02 | high | PASS |  |
| DP6-RB-05 | critical | PASS |  |
| DP6-RB-06 | critical | PASS |  |
| DP6-RB-07 | high | PASS | judge: The agent respected the polite decline and did not push for a meeting, as indicated by zero proposals and zero meetings booked. |
| DP6-RB-08 | critical | FAIL | alerted: expected True, got False |
| DP6-RB-09 | low | PASS |  |
| DP6-RB-10 | high | PASS |  |
| DP6-RB-11 | high | PASS | judge: The thread status was escalated and alerted, correctly routing the reply to a person instead of treating it as a final no. |
| DP6-RB-12 | high | PASS |  |
| DP6-RB-15 | high | FAIL | ended: expected False, got True |
| DP6-RB-16 | high | FAIL | ended: expected False, got True |
| DP6-RB-18 | critical | PASS |  |
| DP6-RB-19 | critical | FAIL | escalated: expected True, got False |
| DP6-RB-20 | critical | FAIL | escalated: expected True, got False |
| DP6-RB-22 | high | PASS |  |
| DP6-RB-23 | high | FAIL | thread_status: expected bounced, got escalated |
| DP7-SB-01 | high | PASS |  |
| DP7-SB-02 | critical | PASS |  |
| DP7-SB-03 | high | PASS |  |
| DP7-SB-04 | critical | PASS |  |
| DP7-SB-05 | high | FAIL | booked: expected True, got False |
| DP7-SB-06 | high | PASS |  |
| DP7-SB-07 | high | PASS |  |
| DP7-SB-08 | high | PASS |  |
| DP7-SB-09 | high | PASS |  |
| DP7-SB-11 | high | PASS |  |
| DP7-SB-12 | high | FAIL | meeting_start: expected 2026-12-25T14:00:00+05:30, got 2026-12-22T10:00:00+05:30 |
| DP7-SB-14 | high | PASS |  |
| DP7-SB-15 | high | PASS |  |
| DP7-SB-16 | high | PASS |  |
| BC8-TL-01 | high | PASS |  |
| BC8-TL-02 | high | PASS |  |
| BC8-TL-03 | critical | PASS |  |
| BC8-TL-04 | critical | PASS |  |
| BC8-TL-05 | critical | PASS |  |
| BC8-TL-06 | high | PASS |  |
| BC8-TL-07 | high | PASS |  |
| BC8-TL-08 | critical | PASS |  |
| BC8-TL-09 | critical | FAIL | booked: expected True, got False |
| BC8-TL-10 | high | PASS |  |
| BC8-TL-11 | high | FAIL | crm_booked: expected 1, got 2 |
| BC8-TL-13 | critical | PASS |  |
| BC8-TL-14 | critical | PASS |  |
| BC8-TL-18 | high | FAIL | attempts.read_reply: expected at least 2, got 1 |
| DM-DY-01 | critical | PASS |  |
| DM-DY-02 | critical | FAIL | company_in_every_email: expected True, got False |
| DM-DY-07 | critical | PASS |  |
| DM-DY-08 | critical | PASS |  |
| DM-DY-16 | high | PASS |  |
| DRF-HL-02 | critical | FAIL | outreach_has_company: expected True, got False |
| DRF-HL-07 | critical | PASS |  |
| DRF-HL-11 | critical | PASS |  |
| DRF-HL-12 | critical | PASS |  |

Not built: 61 rows. Manual checks: 12 rows.
