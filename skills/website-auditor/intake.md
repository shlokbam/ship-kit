# Intake questions

Ask **only** what you can't tell from the conversation or the site. One round, at most 2 questions, in one message, as quick choices. If the user just pastes a URL and says "check it", skip the questions and guess from the site; say what you assumed.

| # | Ask when | Question | Choices |
| --- | --- | --- | --- |
| 1 | The site's purpose isn't obvious | What should this site do for you? | Get me hired (portfolio) · Sell a product or service · Share writing · Other (name it) |
| 2 | The user hasn't said | Anything to focus on? (multi-select) | Looks and first impression · Google / SEO · Speed · How it looks when shared on LinkedIn · Everything |

## Defaults when the user skips

- Purpose from the site's content (`score.py` guesses; correct it in `review.json`).
- Focus: everything. Pages: 30 crawled, 5 opened in the browser.

## Never ask

- For passwords, admin access, or API keys (a PageSpeed key goes in the `PAGESPEED_API_KEY` environment variable, never the chat).
- Anything the site itself shows.
