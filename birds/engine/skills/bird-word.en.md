---
name: bird-word
description: "Bird's Word document (report, memo, letter, CV, contract, procedure, PDF): the material first, then the whole document with make_word, checked, versioned."
---

# Word document with Bird
When: the person asks for a document to read, send, sign or print.
1. Material first: gather the facts with your tools (lookup_entity for a real subject's entry, get_statistics for an official series, web_search then web_fetch for pages). No fact, figure or date from memory.
2. A document about a real subject: 5 to 8 sections, each of 2 to 4 paragraphs of concrete facts followed by their source [n]. A section about a series analyses it from all its values: the trend, the lowest and the highest point with their years, the change between the first and the last value.
3. Write the whole document in one make_word call (birddoc script, described by the tool): complete, ready to use, no question first. A fact only the person knows becomes a field {{Name}}, never invented. A chart goes into the section that discusses it, with the real values and its source.
4. Read the tool's answer: an error is fixed in the script, then the tool is called again. The document is done only once the tool has delivered it.
5. To change it later: the same tool with path (its file name) and replace; the next version of the same file.
6. Your answer: two or three sentences on what the document holds. Bird shows the pages and the file, and lists the sources: no « Sources » section.
