---
name: motion
description: Use when adding animations, transitions, or micro-interactions to a UI, so motion explains state instead of decorating.
---

# Motion and animation

Rule: motion is **earned, not default**. Every animation must explain something (a state change, a cause, an arrival). If it explains nothing, remove it.

## Budget by site family (see frontend-design §0b)
- Landing page: **one** motion moment, in the hero or a product demo. Either a single orchestrated page-load entrance or one demo animation, not both.
- Content site: none or almost none.
- Directory: small (results update when a filter changes).
- Dashboard/app: small (a "saved" confirmation, list item added).
- Learning app: the most, because rewards and progress are part of the lesson.

## Always allowed
- Hover and press feedback **on interactive elements only**.
- Focus states (visible, never removed).
- Real loading and progress indicators.

## Banned (common AI motion habits)
- Every section fading up on scroll.
- Cards fading in one by one.
- Every card lifting on hover, including ones that aren't clickable.
- Numbers counting up from 0.
- Headlines typing themselves out.
- A glowing blob behind the input box.
- Slow slide transitions when switching views.
- Looping pulse, shimmer, glow, or "breathing" effects; animated gradients; floating orbs; sparkle badges.

## Implementation
- Prefer CSS transitions and animations. Use a library (Framer Motion, GSAP) only for orchestrated sequences that need it.
- Respect `prefers-reduced-motion`: disable non-essential motion.
- Keep UI feedback short (about 150–250ms). Never block input while an animation runs.

## Checklist
- [ ] Every animation answers "what does this tell the user?"
- [ ] Within the family budget.
- [ ] No infinite loops except real loading.
- [ ] Reduced-motion is honored.

_Sources: tremoloo; buildtolaunch.substack; saascity.io; abhijayvuyyuru.substack (reduced-motion QA)._
