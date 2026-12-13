---
name: ai-image-generation
description: Use when generating or directing AI images (hero art, product shots, illustrations) for a project, so outputs look deliberate rather than generic.
---

# AI image generation

- **Prompt as a brief:** subject, context, light source and time of day, mood, palette, texture or grain, and a reference point (photographer, film, era). Example: "close-up portrait, late-afternoon window light, muted palette, slight grain, editorial."
- **Start from references.** Use image-to-image with photos, paintings, film stills, or sketches, not text alone.
- **Negatives up front.** Decide what it must not be before generating (lens flare, symmetrical centered composition, teal-orange "cinematic" grade, oversaturation).
- **Fresh brief per project.** Don't reuse saved prompts across projects.
- **Generate many, keep few.** Produce many variations and curate hard. Never ship the first few outputs by default.
- **Log rejections.** Write down why each output failed (too centered, too saturated, wrong skin, too many competing elements) and fold that into the next prompt.
- **Know model weaknesses** and route around them. Use different models per stage (base, upscale, specific element), then composite.
- **Edit after generating:** color grade, mask off-target elements, add texture, composite with real photos.
- Keep a **style library** of reference images, lighting setups, palettes, and artist directions, not just a prompt folder.
- For UI, prefer real photos or product screenshots over generated art (see `frontend-design` §6).

_Source: openart.ai "How to avoid AI slop"._
