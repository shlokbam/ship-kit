<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/hero-dark.png">
    <img alt="Ship Kit: from code to a live site, checked at every step" src="./assets/readme/hero-light.png" width="100%">
  </picture>
</p>

<p align="center">
  <img alt="skills" src="https://img.shields.io/badge/skills-3%20of%203%20released-FF5A1F?style=flat-square&labelColor=0B0B0A">
  <img alt="Agent Skills format" src="https://img.shields.io/badge/format-Agent%20Skills-F2EFE7?style=flat-square&labelColor=0B0B0A">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-F2EFE7?style=flat-square&labelColor=0B0B0A">
  <a href="https://shlokbam.in"><img alt="shlokbam.in" src="https://img.shields.io/badge/by-shlokbam.in-F2EFE7?style=flat-square&labelColor=0B0B0A"></a>
</p>

**Ship Kit** is a hub of three agent skills that take a project from code to a live site. Each one owns one stage, so they never step on each other: **audit the code before you ship, ship it, then audit the live site.**

Built for people who build fast with AI tools and want to ship something they can stand behind.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/stages-dark.png">
    <img alt="Three stages: Vibe Code Auditor before shipping, Ship It to go live, Website Auditor after launch" src="./assets/readme/stages-light.png" width="100%">
  </picture>
</p>

## ▪ The skills

| # | Skill | Stage | What it does | Status |
| --- | --- | --- | --- | --- |
| 01 | [**Vibe Code Auditor**](./skills/vibe-code-auditor) | Before shipping | Audits AI-written code across eight areas: security, fake packages, logic and flow, completeness, AI-call safety, dependencies, README and docs, code quality. Gives a verdict and a score, then offers safe fixes one at a time. | ✅ v1.0.0 |
| 02 | [**Ship It**](./skills/ship-it) | Going live | Detects your stack and what would break on a host, compares 3–4 hosts with live prices (USD and INR), recommends one setup with its region, and gives a step-by-step guide plus the config files. | ✅ v1.0.0 |
| 03 | [**Website Auditor**](./skills/website-auditor) | After launch | Audits the live site the way Google, LinkedIn and a visitor see it: raw HTML, a real browser on desktop and phone, and Lighthouse. Gives a Technical and a Story score, screenshots, fixes with the exact page and element, rewrites, and the link preview. | ✅ v1.0.0 |

Each skill lives in its own folder under [`skills/`](./skills), with a ready-to-upload ZIP in [`dist/`](./dist).

## ▪ How they fit together

| Skill | Looks at | Leaves alone |
| --- | --- | --- |
| Vibe Code Auditor | Your source code and repo | Hosting, the live site |
| Ship It | Your stack and where it runs | Code quality, how the site looks |
| Website Auditor | The live site, as a visitor sees it | Your source code, your hosting setup |

Use one, or run all three in order on the same project.

## ▪ Built the same way

Every skill in the hub follows the same standard:

- **Asks first:** one short round of questions, only for what it can't work out itself.
- **Safe by default:** read-only unless you approve a change. It never logs into your accounts, never runs deploy commands for you, and never prints a secret.
- **Exact where it matters:** checks and numbers come from scripts, not guesses. Prices and platform details are looked up live.
- **Clear labels:** every finding is ranked 🔴 must fix, 🟡 should fix or 🟢 polish, with exactly where it is (file and line, or page and element), why it matters and the fix.
- **Tested:** each skill ships with its own test suite, run on sample projects of different kinds.
- **Versioned and open:** MIT licensed, with a changelog.

## ▪ Install

<details>
<summary><b>Claude app</b></summary>

Download the skill's ZIP from `dist/` and upload it in the app's skills settings.
</details>

<details>
<summary><b>Claude Code</b></summary>

```bash
git clone https://github.com/shlokbam/ship-kit
cp -r ship-kit/skills/<skill-name> ~/.claude/skills/
```
</details>

<details>
<summary><b>Other agents</b></summary>

Any agent that supports the open [Agent Skills](https://agentskills.io) standard can load a skill folder as it is.
</details>

## ▪ Also in SHIP THE SKILL.

[**shlokbam/skills**](https://github.com/shlokbam/skills): standalone skills that each do one job, starting with **Prompt Upgrader** (turns a rough prompt into a structured one). Sets of skills that work together, like Ship Kit, get a repo of their own.

---

<p align="center">
  <sub>SHIP THE SKILL. · MIT · built by <a href="https://shlokbam.in">Shlok Bam</a> · <a href="https://www.linkedin.com/in/shlokbam">LinkedIn</a> · #ShipTheSkill</sub>
</p>
