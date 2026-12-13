# Standing UI rules (short; paste into CLAUDE.md / project instructions)

- Start UI work from a concept drawn from the app's world (not "clean/minimal/premium"). Explore 3 directions before committing to one. Render screenshots and critique them for generic patterns before calling it done.
- Before any UI work: list the defaults you'd pick (font, palette, hero, card grid, icons, animations), then avoid them unless there's a stated reason.
- Commit to a direction first: a hex palette, 1–2 typefaces (never Inter, Roboto, or Arial by default), one memorable signature element. Explain it in 2 lines, then code.
- Keep tokens and approved and rejected choices in DESIGN.md. Read it before every UI change, and never invent values.
- Banned unless chosen: purple/hue gradients, gradient text, glows, glassmorphism, emoji icons, pill badge over a centered hero, 3 icon-topped feature cards, uppercase tracked labels, sparkles/bolt/brain icons, fade-up-on-scroll everywhere.
- Never invent stats, logos, testimonials, or prices.
- Motion only when it explains something. Respect prefers-reduced-motion.
- Don't claim something works or passed unless you actually ran it.
