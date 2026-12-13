# Changelog

## 1.0.0 — unreleased

First version.

- Eight areas, 74 rules: security, fake packages (live PyPI/npm lookup), logic and flow, completeness, AI-call safety, dependencies and config, README and docs, code quality.
- Strictness by audience: demo, real users, payments/personal data.
- Claude's review step: confirm or dismiss every pattern match, trace the main user flows, add what patterns can't see.
- Scoring script with diminishing penalties for repeats; code quality can't make the verdict red on its own.
- Safe fixes, one at a time with a diff first: `.env.example`, `.gitignore`, unused Python imports, MIT license.
- Test suite: 320 checks on 11 sample apps (planted problems, clean apps, two traps apps), secret-file spy, registry-down and offline modes, fixes, mutation-tested.
