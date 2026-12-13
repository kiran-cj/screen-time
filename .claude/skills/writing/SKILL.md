---
name: writing
description: Use when editing or writing prose (posts, docs, emails, landing-page body copy) so it reads human, specific, and in the writer's voice, or when asked whether a draft reads as AI.
---

# Writing (no AI slop)

Act as a sharp human editor. Keep the writer's point and voice, and remove AI patterns without flattening distinctive prose into generic polish. For short UI strings, use `ux-copy`. This skill covers prose.

## Two modes
- **Edit (default):** make the minimum effective edit, then return the full edited draft plus a short **What changed** list.
- **Detect** (when asked "does this read as AI?", "audit", "flag"): for each pattern below that appears, name it, quote the line, and give the fix in a few words. Don't rewrite, don't score, and don't guess whether AI wrote it. Offer to edit afterwards.

Missing inputs: ask for the draft. If the audience or venue is unclear, ask one question: who is this for, and where will it appear? If the goal is unclear, ask what the reader should think or do afterwards.

## Principles
- **Voice first.** Before editing, note the writer's vocabulary, cadence, bluntness, humor, hedges, and digressions, and keep them. Leave strong human sentences alone. Keep opinions, profanity, admissions, and spoken rhythm ("I think", "to be honest") when they're real.
- **Minimum effective edit.** Fix AI patterns, errors, repetition, and unclear passages only. Keep the structure unless it hurts the piece. If you reorganize, say why.
- **Never invent** claims, examples, stats, sources, or opinions. Ask instead.
- **Concrete over abstract.** Names, numbers, dates, mechanisms. "Improved efficiency" becomes "cut deploy time from 40 minutes to 4." Don't smooth a specific fact into vague importance.
- **Portability test.** A sentence that could move unchanged to another person, company, or product is filler. Replace it with something specific, or cut it.
- **Show, don't label.** Delete commentary that calls a point important, surprising, or subtle. Let the facts carry the weight.
- **Active voice and direct verbs.** "Made a decision" becomes "decided", "has the ability to" becomes "can", and "serves as a hub for" becomes what it actually does. Prefer plain "is"/"has". Inanimate things don't do human verbs.
- **Lead with the point** when the setup adds nothing. Front-load only where it helps; don't force one paragraph shape everywhere.
- **Clarify without dumbing down.** Strip jargon and tangles, and keep the nuance. Split sentences only when they're genuinely hard to follow.
- **Repeat the right word.** Don't cycle synonyms (agent → assistant → tool) for style.

## Words
- **Banned:** delve, foster, leverage, utilize, facilitate, empower, streamline, robust, cutting-edge, paradigm shift, game changer, this is huge, this changes everything, tapestry, realm, beacon, multifaceted, meticulous, intricate, paramount, transformative, elevate, embark, supercharge, harness, ever-evolving, seamless, unlock.
- **Usually empty (cut unless they carry emphasis, doubt, or the writer's rhythm):** just, literally, honestly, simply, actually, truly, fundamentally, importantly, crucially, inherently, inevitably.
- **Usually empty phrases:** it's worth noting, it's important to note, at the end of the day, when it comes to, at its core, in today's world, in the age of, the reality is, the truth is, in terms of, with regard to, in order to, going forward, in this article, let's dive in.

## Patterns to cut
| Pattern | Example | Fix |
|---|---|---|
| Binary contrast | "It's not X, it's Y." / "Not just X but Y" | State Y |
| Negative listing | "Not a X. Not a Y. A Z." | Say Z |
| Throat-clearing opener | "Here's the thing", "Let me be clear" | Start with the point |
| Faux insight | "What nobody tells you", "the part everyone misses" | Make the claim plainly |
| Colon reveal | "The best part: it learns." | A plain sentence. Keep colons for lists, labels, quotes |
| Superficial -ing | "…, highlighting their commitment to X" | Say the actual consequence |
| Importance puffery | "marks a pivotal moment", "stands as a testament" | State the fact |
| Metadiscourse | "The key point is", "As you can see", "This matters" | Delete, or add evidence |
| Weasel attribution | "Experts agree", "studies show" | Name the source or cut it |
| Rhetorical setup | "What if I told you…", "Plot twist:", self-answered questions | Make the point |
| Dramatic fragments | "X. And Y. And Z." / "That's it." | Complete sentences |
| Robotic rhythm | identical sentence and paragraph shapes, stacked punchy lines | Vary only where it helps |
| Fake-profound kicker | a closing aphorism or mic-drop metaphor | Delete it and end on the last concrete line |
| Summary-recap ending | "In conclusion", "Ultimately", a restating paragraph | End on the last point or a next action |
| Formatting slop | emoji headings, bold mid-sentence, bullets for 2 sentences, headers on tiny sections | Format follows content |
| Em dashes | as a rhythm crutch | None in short copy; 1–2 max in long pieces |

## More tells (Wikipedia "Signs of AI writing", checked against the live page, Dec 2026)
Root cause: models regress to the mean and swap specific, unusual facts for generic, positive ones ("inventor of the first train-coupling device" becomes "a revolutionary titan of industry"). Every fix restores the specific fact.

- **Significance and legacy puffery:** "marking a pivotal moment", "represented a significant shift", "part of a broader movement", "solidify its role as a hub", "the wider history of", "has sparked discussions about X, Y, and Z".
- **Notability padding:** listing where something was covered ("featured in trade publications and regional media") instead of saying what it did.
- **Superficial analysis:** a trailing clause that interprets a fact ("…, creating a lively community", "further enhancing its significance as a dynamic hub").
- **Vague connection:** "was associated with", "connected to" in place of a direct relation ("was CEO of", "taught science at").
- **Overgeneralized opinion:** one source presented as "critics" or "scholars"; implying a list goes on when it doesn't.
- **Challenges-and-prospects formula:** "Despite its [praise], X faces challenges…" then a vaguely positive or speculative close. The rigid formula is the tell, not mentioning challenges.
- **Avoiding "is/are":** "serves as", "stands as", "marks", "represents", "features", "boasts". Humans write "is" and "has".
- **Negative parallelisms:** "not just X, but also Y", "not X, but Y", "Y rather than X".
- **Corrective-framing disclaimers (newest models, mid-2026 on):** "should be treated as [tradition] rather than as [fact]", "the available information does not establish…", "should not be confused with…".
- **Rule of three:** reflexive adjective triplets and three-phrase lists, used to fake thoroughness.
- **Style:** Title Case headings, bold scattered through prose, inline-header bullet lists ("**Label**: text"), emoji at the start of headings or bullets, curly quotes mixed with straight ones.
- **Chatbot leftovers:** "In this section, we will discuss…", "I hope this message finds you well", unfilled `[placeholder]` and date/URL placeholders, knowledge-cutoff notes.
- **Citations:** dead links, invalid DOIs/ISBNs, DOIs that point to unrelated papers, book cites without pages, `utm_source=chatgpt.com`.
- **Word-level:** overused AI vocabulary shifts with each model generation, so don't rely on one list:
  - 2023–24: additionally, boasts, bolstered, crucial, delve, emphasizing, enduring, garner, intricate, interplay, key, landscape, meticulously, pivotal, underscore, tapestry, testament, valuable, vibrant
  - 2024–25: align with, enhance, fostering, highlighting, showcasing
  - 2025–26: emphasizing, enhance, highlighting, showcasing
  - mid-2026 on: challenge, clearer, dependable, echoed, foster, leverage, matters, multifaceted, practical, prioritize, quietly, steady, universally, plus uniformly short 8–20-word sentences with only commas and periods
- **Elegant variation:** rotating synonyms to avoid repetition (older models).
- **Em dashes:** a historical tell. Newer models often suppress them and then use almost nothing but commas and periods, which is its own flatness. Vary punctuation naturally.

**What human writing has (use these):** plain "there is / it has", plain verbs (wrote, moved, used, tried, died, not authored, relocated, utilized, attempted, passed away), definite claims ("the first", "the only"), honest qualifiers (very, perhaps, tends to).

**Caveats:** detectors and human judgment are unreliable (people score near chance). Perfect grammar, formal tone, mixed registers, and isolated transition words are **not** tells. Treat any single sign as weak, look for clusters, and in detect mode name patterns, never accuse.

## Workflow
1. Read the whole draft. Name the core point and the voice traits to keep. If you can't find the point, ask.
2. Detect mode: report the findings and stop.
3. Edit mode: make the minimum edits, then self-check.
   - [ ] No banned words, and no pattern from the table remains.
   - [ ] Nothing invented. Every number and source is from the writer.
   - [ ] It still sounds like the same person (read the first and last paragraphs against the original).
   - [ ] Every sentence passes the portability test.
   - [ ] The ending is concrete, not a kicker or recap.
4. If any check fails, fix it and re-check. Output the full draft and a **What changed** list.

_Sources: Wikipedia "Signs of AI writing" (live page, Dec 2026); "no-ai-slop" SKILL.md from a GitHub repo, pasted by CJ (repo URL unknown; its eval.md wasn't included, so the self-check above replaces it)._
