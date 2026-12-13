# Skills library (drafts)

One folder per discipline. Include only what a project needs.

| Skill | Covers |
|---|---|
| frontend-design | defaults audit, site families, direction, DESIGN.md, slop tells, spacing/color/type/icons, hero exception, done check |
| motion | motion budget per family, banned AI motion habits, reduced motion |
| ux-copy | plain headlines, one CTA, no hype or invented proof |
| landing-page | intake → plan → approval → build order for marketing pages |
| qa-launch | PASS / NEEDS FIX / NOT TESTED launch checklist |
| writing | edit/detect AI prose patterns, keep the writer's voice, banned words |
| security | authz/BOLA, sensitive fields, AI-diff review, security tests, release gates, vuln reports |
| testing | test levels, failure-mode tests, 3-layer ML/LLM testing, AI-assisted testing rules |
| ai-features | success criteria, eval sets, red teaming, RAG/agents, drift, CI gates |
| ai-image-generation | briefs, references, curation, and editing for AI images |

Planned as links arrive: backend, database-design, ...

## Project-instructions version (paste into CLAUDE.md or project instructions)
See `PROJECT-INSTRUCTIONS.md`.

## External tools worth plugging in (third-party, unvetted)
- Anthropic `frontend-design` plugin: `/plugin install frontend-design@claude-plugins-official`
- Impeccable (Apache-2.0): `npx impeccable install`; `npx impeccable detect <url>` audits a live site
- Hallmark (MIT): `npx skills add nutlope/hallmark`; `hallmark audit index.html`
- Taste Skill: `npx skills add https://github.com/Leonxlnx/taste-skill --skill "design-taste-frontend"` (dials: variance, motion intensity, density)
- elayadesign AI Design Skills (MIT): `npx skills add elayadesign/ai-design-skills --skill landing-page-design`
- Awesome DESIGN.md / getdesign.md: starter DESIGN.md files; lint with `npx @google/design.md lint DESIGN.md`

## Links processed
1. https://www.tremoloo.com/blog/how-to-make-ui-look-less-like-ai-slop
2. https://medium.com/@redefy.design/how-to-create-ui-designs-that-dont-look-like-ai-slop-4b60e6b7ded7 (image-only steps; text used)
3. https://uxdesign.cc/how-to-de-slopify-your-designs-4c40c57c1dc9
4. https://abhijayvuyyuru.substack.com/p/how-to-make-your-website-not-look
5. https://x.com/tobiadonadon_/status/2106430529113301163 (text pasted by CJ) → frontend-design
6. https://buildtolaunch.substack.com/p/fix-ai-slop-website-design (8-step prompts paywalled; free part used)
7. https://www.askglitch.com/guides/how-to-make-ai-websites-not-look-ai
8. https://saascity.io/blog/stunning-frontend-designs-vibe-coding-avoid-ai-slop
9. https://openart.ai/blog/how-to-avoid-ai-slop/
10. Pasted "no-ai-slop" SKILL.md (GitHub repo, URL unknown) → writing, ux-copy
11. https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing (verified from live page) → writing
12. https://www.jcperen.com/articles/ai-slop-web-application-security/ → security
13. https://www.forbes.com/councils/forbestechcouncil/2026/11/05/ai-slop-is-turning-bug-bounty-programs-into-a-security-liability/ → security
14. https://www.herodevs.com/blog-posts/what-is-ai-slop-in-security-a-plain-language-guide-to-ai-generated-vulnerability-reports → security
15. https://www.bugcrowd.com/glossary/ai-slop/ → security
16. https://www.proofpoint.com/us/blog/threat-insight/2026-year-ai-slop → security
17. https://testomat.io/blog/testing-strategy-for-ai-based-applications/ → testing, ai-features
18. https://www.testlio.com/blog/ai-app-testing → ai-features, testing
19. https://www.linkedin.com/pulse/how-test-generative-ai-applications-comprehensive-guide-bosun-sogeke-cjr0e (text pasted by CJ) → ai-features
20. https://katalon.com/resources-center/blog/ai-testing → testing, ai-features
