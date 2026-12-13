---
name: testing
description: Use when planning or writing tests for an app (unit, integration, end-to-end, performance), including apps with ML or LLM features, so tests prove behavior instead of decorating coverage.
---

# Testing

## Principles
- **Start from goals.** Before writing tests, state what the feature must achieve and how it can fail. Test the failure modes (see `security` §4 for access-control tests).
- **A passing test proves nothing if it was weakened.** Never delete assertions, loosen expectations, or mock out the thing under test to get green.
- **Retest after any change** to code, data, requirements, or model version.
- **Never claim tests pass unless they were run.** Report the actual output.

## Levels
| Level | Covers |
|---|---|
| Unit | functions and components (including model wrappers and prompt builders) |
| Integration | data flow between app, database, external APIs, and model |
| End-to-end | real user workflows in a browser (Playwright), at mobile and desktop sizes |
| Performance | speed, latency, resource use, behavior under growing load |

## Apps with ML or LLM features: test in three layers
1. **Data:** completeness, accuracy, consistency, validity; bias across demographic and regional cases; drift over time. Keep training, validation, and test sets separate, and never evaluate on training data.
2. **Model behavior:** accuracy against expected outcomes, robustness to messy input, metamorphic tests (an equivalent input change should give an equivalent output), and explainability where decisions matter (SHAP, LIME).
3. **Deployment:** latency, scalability, reliability, security, monitoring, and A/B tests.

- Outputs vary run to run, so **score against criteria with a threshold** (confidence ranges, rubric scores) instead of exact-match pass/fail. Detailed eval rules are in `ai-features`.
- Send flagged outputs to human review (human in the loop).
- **Track quality across model versions.** Re-run the same eval set after every model or prompt change to catch drift.
- Edge conditions for vision features: occlusion, motion blur, poor lighting, busy backgrounds. Observe how quality degrades, not just whether it fails.
- **Thresholds, not binary:** e.g. accuracy ≥ 90% as an automated quality gate in CI/CD.
- Automate data checks (missing values, schema drift) alongside code tests.
- Test across devices, regions, and languages.

## Using AI to write and run tests
- AI can draft test plans, cases, and synthetic data (useful when real data is restricted). Review every generated test and check that it asserts something meaningful.
- **Synthetic data:** specify the parameters (ranges, time zones, locales, edge values), never just "some data".
- **Prioritize by risk** and real usage (most-used flows, drop-off points).
- **Waits:** wait for the element or condition, never a fixed `sleep`.
- **Self-healing locators:** prefer stable selectors (roles, labels, `data-testid`). If a locator "heals", review it, because a heal can hide a real UI regression.
- **Visual regression:** ignore sub-pixel and cross-browser rendering noise, mask zones that change by design (counts, dates), and flag only differences a user would notice.
- **Flaky tests:** measure flakiness from pass/fail history and fix the cause. Don't add retries to hide it.
- **Failure analysis:** group failures by root cause before fixing.
- **AI can't replace** exploratory testing, usability or UX judgment, accessibility judgment, ethical and bias calls, or business-logic understanding. Keep humans on those.

## Checklist
- [ ] Each feature has tests for its failure modes, not only the happy path
- [ ] No test was weakened to pass, and no retries were added to hide flakiness
- [ ] No fixed sleeps; selectors are stable
- [ ] E2E is covered at 390px and desktop
- [ ] AI features have a fixed eval set with thresholds, re-run on every model or prompt change
- [ ] Follow data rules for test data (GDPR, no real PII in fixtures)

_Sources: testomat.io "Testing strategy for AI-based applications"; testlio.com "AI app testing"; katalon.com "AI testing"._
