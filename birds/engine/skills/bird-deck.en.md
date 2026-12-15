---
name: bird-deck
description: "Bird's presentation (slides, pitch, training, results) with make_deck: a story, one idea per slide, real facts, rendered and checked by Bird."
---

# Presentation with Bird
Optional theme= ideas for new files. atlas (one metric then comparison), iris (question then diagram), print (timeline and turning point), rosewood (photo and verified quote), tide (trend then decision), citron (route with split times), sienna (cutaway and details). Adapt freely. Preserve branding on edits.
1. What must the audience understand or decide? Verify facts before designing. Never invent figures. Check the period, unit, denominator and source for each comparison.
Write headers and captions in the requested language too. Keep proper names intact. Compare options with d.compare, one shared criterion per row. Give each slide a new point. Instead of copying earlier bullets, show a concrete example or implication if the evidence supports it.
2. Write a birddeck script with make_deck. Design the cover around the subject. Use a credited, verified photo if it explains the point. For an illustrated poster without a photo use theme="auto" and motif="auto" in Deck, then d.cover(). Pick a palette from the subject and reserve the accent for the decisive detail. Align elements and vary scale. Each headline states a finding the visual supports. Show the requested figures. Choose an editable chart for a trend or a labelled diagram with d.custom, d.draw and d.label for a mechanism. For multiple photos use d.custom(title, notes=...) and one d.photo per image with caption=. Keep whole pictures unless cropping was requested. Explain where to look. Vary overview and detail as the story warrants. Avoid recurring grids of cards. Keep all requested items visible. Count any continuation slides from d.bullets. Cite evidence with source=.
3. Respect the requested total including the cover. Otherwise, choose the slide count to fit the content and audience. For a translation, preserve the slide count, order and layout unless asked otherwise. Use d.save(sources_slide=False) to keep references in the notes without adding a slide.
4. Read the rendering checks. Resolve clipping, overlaps and illegible captions by simplifying the composition, then run the tool again and check the new rendering. For a delivered deck use path and replace. Preserve its branding, order and other slides. State the limits of verification if the preview or checks are missing.
5. Sum up what the presentation shows in two sentences.
