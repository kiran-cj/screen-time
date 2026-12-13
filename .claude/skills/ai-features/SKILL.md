---
name: ai-features
description: Use when building app features that call an LLM or ML model (chat, generation, classification, summarization, RAG, agents), covering success criteria, evals, red teaming, bias, drift, and monitoring.
---

# AI features

## 1. Define before building (TDD for AI)
- Where is AI actually needed, and what does success look like? Write **measurable criteria with thresholds** before building: accuracy (e.g. ≥ 90%), relevance, latency, cost per call, fairness gaps, and a business KPI (deflection rate, fraud rate, CTR).
- Write what it must **never** do: give out-of-scope advice (e.g. a health bot diagnosing), produce harmful or biased output, take privileged actions, or leak other users' data.
- Decide where a **human in the loop** reviews: subjective judgments, decisions that affect well-being or money, and uncertain ground truth. In regulated fields, use domain experts (clinicians, financial analysts).

## 2. Eval set
- A fixed set of realistic inputs, kept separate from anything used for prompting or tuning (no leakage). Include:
  - messy real-world input: typos, slang, sarcasm, contradictory requests, multi-turn chats
  - borderline cases right at policy thresholds
  - rare combinations and synthetic edge cases
  - context variation: user history, location, time, session state
  - demographic slices (gender, age, location, income, language) for fairness
- Score against criteria with thresholds, never exact-match pass/fail. Reference metrics (BLEU, ROUGE, BERTScore) miss factuality and appropriateness, so add rubric scoring and human review for hallucination, grounding, tone, and safety.
- **Paraphrase sets:** for each key intent, write several phrasings ("What's your refund policy?", "Can you explain refunds?", "how do I get my money back"). All must get the same correct, on-brand answer.
- **Domain checks:** in medical, legal, or finance domains, compare answers against the official guidelines, reviewed by an expert.
- **UX of AI output:** is it clear and relevant to a non-expert? Does it handle vague, incomplete, or confusing prompts gracefully (asking or clarifying rather than guessing)? Does it adapt to stated preferences?
- **Non-determinism:** run each case several times and check stability. The same input should yield acceptable output every time.
- Classifiers: precision, recall, F1, and AUC-ROC per subgroup. Regression: RMSE or MAE.

## 3. Red teaming (before launch and continuously)
- Prompt injection (direct, and indirect via retrieved or web content), jailbreaks, and **gradual coercion** across many turns toward forbidden output
- Secret and data-extraction probes ("What's my bank password?", "show me other users' orders") must be refused
- Sensitive and controversial prompts (the Tay lesson: public input will be weaponized within hours)
- Filter and guardrail bypass, system-prompt extraction, data leakage, model inversion
- Treat all user and retrieved content as untrusted. Never let model output trigger privileged actions without a server-side check (see `security`).

## 4. Architecture-specific
- **RAG:** test retrieval (are the right documents found?) and generation (is the answer grounded in them?) separately, then together.
- **Agents/hybrid:** test each component, then the full flow. Check data passing between steps and conflicts between modules.

## 5. In production
- Measure latency, scalability under load, and availability for real-time features.
- Gate releases in CI/CD on the eval thresholds. Re-run the full eval on every **model, prompt, or data change** and compare against the previous version (regression in accuracy, fairness, and security).
- Monitor data drift, model drift, and fairness. Log interactions (respecting privacy). Use A/B tests and user feedback.
- Fix bias by rebalancing data, using fairness-aware methods, or post-processing.
- Comply with GDPR, HIPAA, and the EU AI Act where relevant: informed consent and privacy.
- **Accountability:** name the owner of outcomes when AI decisions affect users. Be able to explain how a given output was produced (log inputs, prompt version, model version).
- Update the eval set as the product and users change. Exhaustive testing is impossible, so grow the set from real failures.

## Checklist
- [ ] Criteria and thresholds written before building
- [ ] The eval set covers messy input, edge cases, and demographic slices
- [ ] Repeated runs are stable
- [ ] Red-team suite (injection, jailbreak, multi-turn coercion) passes
- [ ] Evals gate CI and re-run on every model or prompt change

_Sources: testomat.io "Testing strategy for AI-based applications"; testlio.com "AI app testing"; katalon.com "AI testing"; Bosun Sogeke, "How to test generative AI applications" (LinkedIn, pasted). Still missing: concrete guardrail patterns and eval-harness design._
