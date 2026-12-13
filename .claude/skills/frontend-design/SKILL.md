---
name: frontend-design
description: Use when building or restyling any web/app UI (React, Vue, Tailwind, HTML) so it looks specific and crafted, not like a generic AI template.
---

# Frontend design

Goal: a UI that belongs to *this* product and could not be reused for a competitor. AI output drifts to the statistical median. Every rule here pushes against that default.

## 0. Before any code

### 0a. List your defaults, then avoid them
Write down the choices you would make on autopilot (font, palette, hero layout, card grid, icon set, animations). Treat that list as things to replace unless there's a stated reason to keep one.

### 0b. Name the site family (per page)
| Family | Job | Visual volume | Motion budget |
|---|---|---|---|
| Landing page | one offer, one action, about 5 seconds to land | can be bold | one moment (hero or demo) |
| Content site | text is the product | quiet | none or almost none |
| Directory | the items carry the visuals | quiet frame | small (filter updates) |
| Dashboard/app | a list of the user's own things, more than a wall of charts | neutral | small (a "saved" confirmation) |
| Interactive tool | the input and the result are the product | quiet frame | feedback only |
| Learning app | small steps, visible progress, colors with fixed meanings | warm | most (rewards are part of the lesson) |

### 0c. Find a concept: an idea, not an adjective
Start from a **visual concept from the app's world** that drives type, layout, color, illustration, and motion. Examples: a running app built around an athletics track, a sleep app as a village slowly going to sleep, a plant app as paper cut-outs, an Italian-learning app borrowing from Neapolitan playing cards. "Clean", "minimal", and "premium" are not concepts.

**Explore three directions before committing.** Sketch 3 genuinely different concepts (palette, type, layout idea, signature each), compare them against the product, and only then continue with one. Never build on the first idea by default.

### 0d. Write the direction (five lines)
- **Product:** what it does and for whom, in one plain sentence.
- **Character:** 2–3 concrete words, or a named tone (editorial magazine, brutalist raw, retro-futuristic, pixel-art game, 90s OS chrome). Banned: clean, modern, sleek, premium, professional.
- **World:** the material or domain it belongs to (paper ledger, rail map, lab bench). It sets the neutral tint and the accent hue.
- **Moments:** 1–2 places that get rich color or detail.
- **Signature:** one small detail reused consistently (a status dot, a route line, a stamp).

Then commit to: a **hex palette**, **1–2 typefaces** (a distinctive display face plus a refined body face), and **one memorable element**. Explain the choices in 2–3 lines before writing code.

### 0e. Anchor to a reference
- Never style from a one-line brief ("make it modern", "make it look less vibecoded"). Use a reference image, a Figma frame, or a precise verbal style, and say what you like about it.
- A supplied mockup or Figma file is the source of truth: recreate it exactly, with no embellishments.
- For full sites: gather references (Dribbble, Mobbin, a swipe file), wireframe, settle the layout, then build.
- Digital and geometric styles reproduce well in code. For organic looks, use real assets (photos, scans, textures).
- Borrow a style, never copy a specific designer's or product's work.

### 0f. Persist decisions in `DESIGN.md`
Keep one `DESIGN.md` in the project root: tokens (colors as CSS variables, type scale, spacing scale, radii), component rules, **approved choices**, and **rejected choices**. Read it before every UI change. Never invent a value that isn't in it.

**Template test:** swap in a competitor's name. If the screen still fits, push the copy, visuals, or signature further.

## 1. Slop tells (banned unless the direction explicitly chose it)

One tell alone says little; **stacking** is what reads as AI. Most AI pages show 6+ of these.

**Type and color**
- No font chosen, or Inter, Roboto, Arial, or the system default.
- Purple-to-blue (any hue-to-hue) gradients; gradient text; purple gradient on white.
- One headline word in the accent color or gradient (and its cousin: a serif headline with one italic orange word).
- Gray text on colored backgrounds.
- Glows, colored shadows, radial washes, glossy blobs, orbs, neon borders, glassmorphism/frosted panels.
- Many near-identical tints where three text roles would do.

**Layout and components**
- Centered hero with a pill badge above the headline and two buttons below.
- Hero → 3 icon feature cards → CTA → footer.
- A grid of 3–4 feature cards, each topped by a rounded icon tile; bento grids under an uppercase "FEATURES" label.
- Cards nested in cards.
- shadcn/ui (or any kit) defaults with only the primary color changed.
- Lucide (or any one set) used purely by default. Picking it is fine; keep it only if it was chosen.
- "AI" icons: sparkles, lightning bolt, brain.
- UPPERCASE micro-labels with wide letter-spacing; "New ✨" badges; emoji as icons.
- Unearned density: cards, badges, icons, and helper text with no job.
- Arbitrary one-off values (`mt-[13px]`).
- Filler sparklines or icons on stat cards.
- **Invented content:** fake stats, logos, testimonials, prices, guarantees. If there's no proof, omit the section.

**The three stock "flavors"** (recoloring only moves you between them): purple-gradient SaaS, bento grid, cream and serif.

Dark themes are fine. A dark UI is a valid direction when it suits the product; only the frosted-glass and glow effects listed above count as tells.

## 2. Workflow

1. **Audit first.** List every tell with its location before editing. For an existing page, find the 5 most concrete issues (hierarchy, type, spacing, repeated sections, primary CTA, mobile, real content).
2. Mark each tell **fix**, **keep (chosen for a reason)**, or **false alarm**.
3. Build or fix in layers, finishing each across the whole page: structure/layout → spacing → copy (`ux-copy`) → type → color/theme → motion (`motion`) → polish.
4. Change one section at a time.
5. **Render at real size** (e.g. iPhone resolution with the platform's fonts, plus desktop) using Playwright or a browser. Judge the screenshot, not the code.
6. **Critique pass** on the render, hunting for generic component patterns, weak hierarchy, inconsistent spacing, repetitive cards, unneeded gradients, and template layouts. If anything feels generic, refine and re-render.

Loop: **concept → 3 directions → design → render → critique → refine.** Ten AI apps side by side shouldn't feel like the same product. Different apps should feel like different worlds.

## 3. Spacing and layout
- Use a **4px grid** (or the spacing scale in DESIGN.md). No arbitrary values.
- Equal things get equal sizes. Space inside a group is smaller than space between groups.
- Nav rows are **32–36px** tall. Sidebars break first.
- Landing and content pages may use asymmetry, overlap, grid-breaking elements, and generous negative space instead of a centered stack. Apps stay on a strict grid.
- Constrain line length for body text.

## 4. Color
- **One neutral ramp** tinted toward the World. **Three text roles.** **One accent**, used rarely: the primary action or the single key number.
- Colors have fixed meanings across screens (success always looks the same).
- Apps and dashboards: neutral surfaces. Landing pages may use an atmospheric background (noise texture, layered tones) if the direction calls for it, never a default gradient.
- Borders are hairlines at **6–10% of the text color**.
- Check contrast (WCAG AA minimum).

## 5. Typography
- In app UI, use **two weights only: 400 and 500**. Hierarchy comes from size and color.
- A display face for headlines (e.g. Playfair Display or Bebas Neue, chosen for the World, not by habit) and a body face. At most 2 families.
- Numbers use `tabular-nums` and one format per screen (`$48,210` and `$124,860.40` don't belong together).
- Use sentence case.

## 6. Icons and imagery
- One line-icon set, **16–18px, 1.5px stroke, text color**. No emoji.
- Real photographs and screenshots of the actual product over illustrations or blobs. Use licensed sources only (e.g. Unsplash, Google Fonts).

## 7. Details
- **Nested radii:** inner radius = outer radius − padding.
- **Stat cards:** label, large figure, change with its comparison ("+4.2% vs last week"). Nothing else.
- Replace decoration with the product itself: a carefully drawn chart, a real object, real data.

### Hero component exception (the Moments budget)
Richer treatment is allowed only on the **1–2 highlight components per screen** named in Moments (e.g. the key metric card). Use generous padding, a visible or meaning-tinted stroke, a mesh-gradient background with inverted text, and soft layered shadows. Add one property at a time and keep it only if the component reads better. If every card is a hero, none is.

## 8. Done check
- [ ] No unchosen tell from §1 remains (grep: `gradient`, `shadow-` with color, `blur`, `backdrop`, emoji, `uppercase tracking-`, `-[`, `Inter`).
- [ ] Spacing is on the grid. ≤3 text colors, 1 accent, ≤2 weights in the app UI, ≤2 font families.
- [ ] No invented content.
- [ ] The template test passes.
- [ ] Side-by-side with a site you admire: name the 3 biggest differences and fix them.
- [ ] Run `qa-launch` before shipping.

_Sources: X post by @tobiadonadon_ (concept-first redesign skill); tremoloo (unslop method, Damir Sokolovsky, CC BY 4.0); Redefy Design (Medium); uxdesign.cc "How to de-slopify your designs"; abhijayvuyyuru.substack; buildtolaunch.substack (120-page study); askglitch.com; saascity.io._
