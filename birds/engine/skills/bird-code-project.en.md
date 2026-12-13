---
name: bird-code-project
description: "Verified code project the Bird way: the manifest's commands, the starting state, small steps, nothing « done » without a check."
---

# Verified code project with Bird
1. Inspect the project and its instructions. Look up start, test and build commands in the README and manifest if present. Run available tests with run_shell_command before making changes.
2. Make small edits with edit. Read errors, fix their cause and rerun checks. Never remove or weaken tests. Do not claim completion while a check fails.
3. Keep a single file when requested or for a simple example. Otherwise separate concerns across cohesive files following project conventions. Reuse existing components. Avoid duplication, unnecessary dependencies and empty files. On revisions, change only what is needed.
4. Verify the requested result. For a server, start it in the background and make a request. Report the commands you ran, their results and any limitations.

## When building or editing a web interface
- Start with the audience, subject and main action. Preserve existing choices and behavior outside the requested change. Give the first screen a specific title, a focal point and a clear next step. Use deliberate typography, spacing, contrast and a palette drawn from the subject. Vary the composition to suit the content. Avoid generic color blocks and rows of identical cards.
- Give each section a distinct purpose and useful details. Use supplied or verified facts. Omit uncertain details. Never invent figures, reviews or sources.
- Bird’s static preview works offline. For a substantial site, put structure in index.html, layout in style.css and any interactions in script.js. Link them explicitly with <link rel="stylesheet" href="./style.css"> and <script defer src="./script.js"></script>. Verify relative paths and case. Respect a request for one file. Check that available images exist and match their subjects. Never invent URLs or photos. If no image fits, draw an original inline SVG illustration specific to the subject. Disclose missing requested photographs.
- Adapt columns, images, navigation and touch targets to narrow screens. Connect every link and button to a real action. Never fake submission success. Include structured headings, labels, alternative text, keyboard access and visible focus.
- After the last edit, check local resources and script syntax with run_shell_command (node --check script.js when Node is installed). Run the project’s tests. If a browser is available, check the main workflow, errors, keyboard and overflow at 360 and 1280 px. Fix problems and retest. Say what you could not observe.
- Optional HTML/CSS examples for a multi-page site or editorial layouts in bird-web-patterns.
