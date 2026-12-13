---
name: security
description: Use when building or reviewing any web app or API code (auth, data access, logging, config), and when writing or triaging security findings, so AI-generated code ships with verified controls, not decorative ones.
---

# Security

AI-generated code fails security checks often: in Veracode's Fall 2026 benchmark, about 38% of tasks produced a detectable vulnerability. Assistant users also tend to *believe* their code is more secure (Perry et al., 2023). A plausible explanation from the model is unverified until a test proves it.

## 1. Before writing code
Write these down, in the plan or a `SECURITY.md`, and follow them:
- **Sensitive data:** which fields (passwords, tokens, PII, salaries…), and who may see each one.
- **Trust boundaries:** client vs. server, tenant vs. tenant, service vs. service.
- **Authorization rules:** roles, resource ownership, hierarchy (e.g. office or team), and organization boundaries.
- **Approved patterns** for authentication, database access, error handling, logging, and dependencies. Reuse the central versions and never hand-roll a second one.

## 2. Rules
- **Authentication ≠ authorization.** Check authorization on the server for **every record and every operation**, not just on login. A missing record-level check is BOLA (Broken Object Level Authorization). Broken Access Control is #1 on the OWASP Top 10:2025.
- The API enforces the same permissions the UI implies. Hiding a button is not access control.
- Use one central authorization policy. Never duplicate or inline-bypass it.
- API responses **omit sensitive fields** by default (allow-list serializers, never "return the whole row").
- Validate input on the server. Encode output for its rendering context (HTML, attribute, URL, SQL, shell).
- Rate-limit login and other abuse-prone endpoints.
- Audit logs are append-only and tamper-evident, and **never contain passwords, tokens, or secrets**.
- Encryption keys live in a secrets manager or the environment, never in the repo, and their access is restricted.
- Development-only settings (permissive CORS, debug mode, verbose errors, seed admin accounts, disabled CSRF) must not reach a release. Gate them by environment.

## 3. Reviewing an AI-written diff
An agent can change code, tests, config, and dependencies in one diff. Review the **whole** diff, not just the feature file, and look specifically for:
- [ ] Widened CORS, relaxed CSP or cookies, or auth middleware removed or reordered
- [ ] A duplicated or bypassed central authorization check
- [ ] Tests weakened so that they pass (assertions removed, expected failure changed to success, mocks that skip the check)
- [ ] New or upgraded dependencies: confirm each package actually exists in the registry under that exact name (AI hallucinates package names, which attackers squat), is maintained, and is pinned
- [ ] Calls to APIs or functions that don't exist in the installed library version
- [ ] Secrets or sample credentials committed
- [ ] "Controls for show": logging, role checks, or encryption that exist but don't actually protect anything

## 4. Tests that prove it
For every feature, write **how it can fail**, then test that:
- [ ] A user outside the scope gets a 403/404 for another user's or tenant's record (read, update, delete)
- [ ] Each role can do only what its permissions allow
- [ ] Responses don't contain the sensitive fields
- [ ] Protected data and workflow states can't be changed out of order
- [ ] Login rate limiting triggers
- [ ] Logs contain no secrets

## 5. Before merge and release
- Run static analysis (SAST), dynamic analysis (DAST) where possible, dependency and secret scans, and config checks.
- Use **OWASP ASVS 5.0** to turn requirements into verifiable checks. Use the OWASP API Security Top 10 for APIs.
- Release needs a named human owner who can explain the evidence that it's ready. Never claim a check passed unless it was run.
- Track over time: security review time, which permission boundaries have regression tests, production issues, fix time, and open dependency risks.

## 6. Writing or triaging vulnerability reports
AI-written reports have flooded bug bounties: HackerOne's volume more than doubled in 2026, Bugcrowd's queue grew 334% in three weeks, and curl's confirmed rate fell below 5% in 2025 before curl dropped its cash bounty. **The defining trait of slop is the absence of verification, not the use of AI.** AI-assisted research that produces reproducible CVEs is fine.

### Writing a finding (when Claude audits code or reports an issue)
- Test it against the **real** target or code first. Never report a finding you haven't reproduced.
- Include a working, reproducible **PoC** and the exact steps.
- Tie it to observed code (file:line), assets, config, and behavior. Respect scope and real permissions.
- Scope the impact to **what was demonstrated**, not the worst case imaginable.
- Verify every cited CVE, advisory, function, and dependency actually exists and says what you claim.
- Say where AI assisted.
- Label anything unverified as a hypothesis, separate from confirmed findings.

### Slop signs (reject or deprioritize)
- A confident narrative with no evidence; steps that don't reproduce
- Generic text that could describe any target; ignores scope or config
- An exploit step that doesn't follow from how the system works; theoretical-only "exploits"
- Hallucinated CVEs, nonexistent functions or code paths, vulnerable libraries the app doesn't use, invented APIs
- Unconfirmed scanner output repackaged as a report
- Fabricated or altered screenshots and logs
- Severity far beyond what was shown; a submitter who vanishes when challenged

### Triage flow and program setup
1. Read it, then reproduce it.
2. Check it against how the app actually works, assess exploitability, and rank it against other risks.
3. Keep serious-but-partial findings separate from mass-produced speculation.

For a program: require structured fields (affected asset, repro steps, evidence) and a PoC before validation. Rate-limit new accounts. Auto-flag missing evidence, duplicates, and generic language. Send high-impact claims to a human. Reward demonstrated exploitability, useful remediation, and confirmed fixes. Don't raise the bar so high that legitimate researchers are discouraged.

### Dependency risk
CVE feeds are getting noisier: unscored CVEs grew 37x, and maintainers are burning out. For critical libraries, check that a project is still maintained before depending on it, and have a plan if upstream goes quiet.

## 7. Ship hygiene (what gives AI-built apps away to attackers)
Attackers' own vibe-coded tools get caught through the same leftovers. Don't ship them:
- [ ] No template residue ("Acme Corp", lorem, sample users), debug or prompt comments, `console.log` dumps, or test routes
- [ ] No exposed admin panels, dashboards, or `.env`/source maps on the public site; no credentials in client JS
- [ ] Patch promptly. Exploits now target the **patch gap** (fixed upstream, not yet released or deployed), so watch security advisories for your stack and upgrade fast.
- [ ] Secure the supply chain **including agentic workflows**: the agent's tools, the MCP servers it uses, CI tokens, and what it can install or push
- [ ] Any feature that sends user or web content to an LLM must treat that content as untrusted (prompt injection). Never let it trigger privileged actions without a check.
- [ ] Add CSP and subresource integrity to block injected scripts

_Sources: jcperen.com "AI slop and web application security"; Forbes Tech Council "AI slop is turning bug bounty programs into a security liability" (Nov 2026, opinion piece by a security vendor CEO); HeroDevs "What is AI slop in security"; Bugcrowd glossary "AI slop"; Proofpoint "2026: the year of AI slop" (threat insight)._
