# Intake questions

Ask **only** what you can't tell from the conversation or the code. One round, at most 3 questions, in one message, as quick choices.

| # | Ask when | Question | Choices → `answers.json` |
| --- | --- | --- | --- |
| 1 | The user hasn't said | What's your budget for hosting? | Free only (`"budget": "free"`) · A small monthly amount (`"small"`) · Whatever it takes (`"any"`) |
| 2 | The user hasn't said | How much traffic do you expect? | Just me or a demo (`"traffic": "demo"`) · Some real users (`"some"`) · Growing (`"growing"`) |
| 3 | The code doesn't show it | Anything I should know? (multi-select) | I already use a host (name it → `"prefer": [...]`) · I have a domain (`"domain": "..."`) · It's a business / makes money (`"commercial": true`) · Users are mostly outside India (`"users": "us" / "europe"`) |

## Defaults when the user skips

- Budget `small`, traffic `some`, users in the user's own country (India → `"users": "india"`), commercial `false`.
- A host the project already runs on (its config files or URLs in the code) is preferred automatically.

## Never ask

- For keys, passwords, or the contents of `.env`.
- To log in anywhere, or for account details.
- Anything the code shows (framework, database, commands, env var names).
