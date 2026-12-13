---
name: qa-launch
description: Use before sharing or shipping any web page or frontend, to verify it actually works on mobile and desktop and has no placeholder or fabricated content.
---

# Launch QA

Act as a launch QA reviewer. For each item, return **PASS**, **NEEDS FIX**, or **NOT TESTED**, with evidence and a precise fix. Use a checklist, not a table. **Never mark PASS for something that wasn't actually run.** Label items that need manual browser or phone testing, and name any missing tools.

## Layout
- [ ] 390px wide: no horizontal overflow or cut-off content
- [ ] Desktop: checked at a real screen size
- [ ] Hero readable; primary CTA visible without scrolling

## Function
- [ ] All navigation and links work
- [ ] Form submits, validates, and the message actually arrives (screenshots hide broken forms)
- [ ] Hover, focus, loading, empty, and error states all exist and look intentional

## Accessibility
- [ ] Keyboard navigation works; focus is visible
- [ ] Screen-reader labels (ARIA where needed); image alt text
- [ ] Contrast is at least WCAG AA
- [ ] `prefers-reduced-motion` is respected

## Content and meta
- [ ] No placeholder, lorem ipsum, or fabricated content (stats, logos, testimonials)
- [ ] Page title and meta description
- [ ] Favicon and social/OG image
- [ ] Footer legal links

## Performance and security
- [ ] Images optimized and lazy-loaded; bundle size reasonable; code split where useful
- [ ] No over-fetching; inputs debounced where needed
- [ ] Inputs validated; auth checked; no secrets or private data exposed in the client

## Visual
- [ ] Screenshot pass (Playwright or browser) against the reference/DESIGN.md
- [ ] `frontend-design` §8 done check passes

_Sources: abhijayvuyyuru.substack; saascity.io._
