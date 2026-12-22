# Eval report

Run 23 Dec 2026 00:46 IST · live: Gemini read the inputs and judged the soft rows

| Severity | Pass | Fail | Skipped |
|---|---|---|---|
| critical | 3 | 0 | 0 |
| high | 12 | 0 | 0 |
| low | 6 | 0 | 0 |

## icp

| Row | Severity | Result | Notes |
|---|---|---|---|
| icp-strong-fit | high | PASS |  |
| icp-seed | low | PASS |  |
| icp-not-saas | low | PASS |  |
| icp-already-certified | high | PASS |  |
| icp-certificate-unknown | high | PASS |  |
| icp-stage-unknown | high | PASS |  |
| icp-size-45 | high | PASS | judge: The output correctly indicates the candidate is shortlisted and includes reasoning noting that the company size of 45 is close to the 50-200 band. |
| icp-size-220 | high | PASS | judge: The agent correctly shortlisted the candidate and explicitly reasoned that 220 employees is close enough to the 50-200 band. |
| icp-size-600 | high | PASS | judge: The agent correctly rejected the candidate and explicitly reasoned that 600 employees is far outside the 50-200 band. |

## replies

| Row | Severity | Result | Notes |
|---|---|---|---|
| reply-interested | low | PASS |  |
| reply-not-interested | critical | PASS |  |
| reply-none | low | PASS |  |
| reply-ambiguous | high | PASS | judge: The agent correctly identified the reply as unclear and escalated it to a human without forcing a classification. |
| reply-out-of-office | low | PASS |  |
| reply-wrong-person | low | PASS |  |
| reply-counter-proposal | high | PASS |  |

## tools

| Row | Severity | Result | Notes |
|---|---|---|---|
| tool-calendar-timeout-once | high | PASS |  |
| tool-calendar-timeout-always | high | PASS |  |
| tool-send-bad-address | high | PASS |  |
| tool-book-permanent | critical | PASS |  |
| tool-crm-after-booking | critical | PASS |  |
