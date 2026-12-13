# Intake questions

Ask **only** what you can't work out from the conversation or the README. One round, at most 3 questions, all in one message, as quick choices.

| # | Ask when | Question | Choices |
| --- | --- | --- | --- |
| 1 | The user hasn't said and the README doesn't make it plain | What is the app supposed to do? | One or two lines in their words · "Read my README" |
| 2 | The user hasn't said who uses it | Who is it for? This sets how strict the audit is. | Demo or portfolio (`demo`) · Real users (`real`) · Payments or personal data (`sensitive`) |
| 3 | The user hasn't said | Full audit, or specific areas? | Full audit · Security only · Security + AI calls · Pick areas |

## Assumptions when the user skips

- What it does: from the README and the routes/pages; say so in the summary.
- Audience: `real`. Use `sensitive` without asking if the code handles payments (Stripe, Razorpay, PayPal), health or ID data.
- Scope: full audit.

## Never ask

- For keys, passwords or the contents of `.env`.
- To install or run anything.
- Anything the code shows (framework, database, LLM provider, routes).
