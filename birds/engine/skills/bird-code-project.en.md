---
name: bird-code-project
description: "Verified code project the Bird way: the manifest's commands, the starting state, small steps, nothing « done » without a check."
---

# Verified code project with Bird
1. Inspect the project and its instructions. Look up start, test and build commands in the README and manifest if present. Run available tests with run_shell_command before making changes.
2. Make small edits with edit. Read errors, fix their cause and rerun checks. Never remove or weaken tests. Do not claim completion while a check fails.
3. Verify the requested result. For a server, start it in the background and make a request. Report the commands you ran, their results and any limitations.

## When building or editing a web interface
- Start with the audience, subject and main action. Preserve existing choices and behavior outside the requested change. Give the first screen a specific title, a focal point and a clear next step. Use deliberate typography, spacing, contrast and a palette drawn from the subject. Vary the composition to suit the content. Avoid generic color blocks and rows of identical cards.
- Give each section a distinct purpose and useful details. Use supplied or verified facts. Omit uncertain details. Never invent figures, reviews or sources.
- Bird’s static preview works offline. For a new standalone site, use index.html and relative paths with no remote dependencies. Check that available images exist and match their subjects. Never invent URLs or photos. If no image fits, draw an original inline SVG illustration specific to the subject. Disclose missing requested photographs.
- Adapt columns, images, navigation and touch targets to narrow screens. Connect every link and button to a real action. Never fake submission success. Include structured headings, labels, alternative text, keyboard access and visible focus.
- Check resources and the main workflow, including error states. Look for a local browser check such as bird- check-page or the project’s own suite. If available, test interactions, console errors, legibility and overflow at 360 and 1280 px. Fix problems and retest. Say what you could not observe.
