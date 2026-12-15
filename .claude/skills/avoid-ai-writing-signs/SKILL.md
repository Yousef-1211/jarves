---
name: avoid-ai-writing-signs
description: >-
  Write and revise text so it reads as specific, plain, human-quality writing, free of the 60 known "signs of AI writing" catalogued by Wikipedia (puffery about legacy and significance, AI vocabulary like delve/pivotal/tapestry, "not just X but Y", rule of three, em-dash overuse, vague attributions, "Challenges and future prospects" endings, placeholders, chatty "I hope this helps" leftovers, fake or unverifiable citations, utm_source links, and more), in English and Arabic. Use this skill for ANY text meant to be published or read by others, even if the user does not mention AI or style: reports, research papers, articles, blog posts, social media posts and captions, video scripts, newsletters, emails, bios and About pages, press releases, Wikipedia edits, comments and replies, commit messages and changelogs. Also use it when asked to review, humanize, edit or "make it sound natural" for a draft. تقرير، بحث، مقال، منشور، كابشن، سكربت، إيميل، نشر، صياغة، تدقيق.
---

# Avoid AI writing signs

Language models drift toward the statistical average: generic praise instead of facts, the same handful of words, the same sentence shapes. Readers and editors have learned to spot these patterns, and once they spot one they trust the whole text less. This skill turns that catalogue of patterns (the Wikipedia guide "Signs of AI writing", 60 points) into 60 rules, one per point, so that everything you write for the user is concrete, sourced where it needs to be, and in a natural voice.

The aim is good writing, not hiding anything. Where a platform asks people to disclose AI help (Wikipedia, some journals, some schools), the user should still follow that rule.

## When the user gives you their own file

If the user asked only for formatting, translation or particular edits, don't rewrite their words to fix style. Point out the AI-style passages and offer changes instead. Apply the rules in full to text you write yourself.

## Workflow

1. **Write from facts.** Before drafting, collect the specific facts: names, numbers, dates, what happened, who said what. Generic text appears when there is nothing specific to say. If a fact is missing, ask for it or leave it out. Don't fill the gap with significance talk.
2. **Draft plainly.** Use "is", "has", "was". Use the simple verb ("used", not "utilized"). One idea per sentence. Each claim gets its source.
3. **Self-review against the 60 rules.** The quick checklist is below. Read the reference file for a group whenever the text type calls for it, for example `references/citations.md` for anything with references, or `references/comments-and-summaries.md` for replies and commit messages.
4. **Run the checker** on the saved draft. It is a fast safety net, not a judge:
   ```bash
   python3 <skill-dir>/scripts/check_ai_signs.py draft.md        # or: ... - < draft.txt
   ```
   It flags likely hits with rule numbers and line numbers. Decide for each hit whether it is a real problem. A word like "key" or "crucial" can be correct in context. Fix the real problems and run it again.
5. **Don't overcorrect** (rules H-1 to H-8 in `references/human-signs.md`). Don't add typos, slang or forced casualness, and don't strip every transition word. Clean grammar and correct formatting are fine. The goal is specific and plain, not sloppy.

## The 60 rules (quick checklist)

Rule numbers match the points of the Wikipedia guide. Each rule has a full entry (the sign, why it hurts, what to do, before/after) in the reference file named in its group heading.

### Content: `references/content.md`
1. No puffing up significance, legacy or "broader trends", even for minor details such as population or etymology. 1a: don't claim the topic "sparked discussions about X, Y and Z".
2. Don't prove importance by listing where it was covered. Give the fact the coverage reports. 2a: don't stress that it "is listed in" official databases or records. 2b: no "maintains an active social media presence".
3. No superficial analysis tacked on, such as "…, highlighting its importance". Every analytical claim needs a source.
4. State relationships directly ("was CEO of"), not vaguely ("is associated with").
5. No vague attributions ("experts say", "many believe") and no inflating how many sources hold a view.
6. No formula of "Despite its X, it faces challenges… future prospects remain promising".
7. Avoid stock "X and Y" headings, above all "Awards and recognition" and "Legacy and impact".

### Language and grammar: `references/language.md`
8. Watch the AI vocabulary lists (English and Arabic): delve, pivotal, crucial, tapestry, testament, underscore, showcase, foster, landscape, vibrant, enhance, multifaceted, leverage, quietly, يُعدّ، محوري، نسيج، شهادة على، يسلط الضوء، يعزز…
9. Use "is/are/has". Don't swap them for "serves as", "stands as", "marks", "represents", "refers to".
10. No negative parallelisms: "not just X but Y", "it's not X, it's Y", "Y rather than X", "ليس مجرد… بل".
11. Don't open with a list title or broad topic phrased as if it were a proper noun.
12. Don't default to triplets ("fast, simple, and reliable"). Use the number of items the facts have.

### Style: `references/style-and-markup.md`
13. Sentence case headings, not Title Case.
14. Bold only where it is really needed, and no stray asterisks.
15. Don't turn prose into "**Label:** text" bullet lists.
16. Correct heading levels. Don't repeat the document title as a level-1 heading inside the body.
17. No emoji in headings or bullets, unless the platform's voice calls for them (some social posts).
18. Use straight quotes where the medium expects them (wikitext, code, plain-text forms).

### Words meant for the user that leak into the text: `references/user-communication.md`
19. No chat leftovers in the deliverable: "Certainly!", "Here is your article", "I hope this helps", "Let me know if…".
20. No hedging disclaimers: "information is not publicly available", "it is important to note", "should be treated as… rather than…", "does not establish…", "should not be confused with…".
21. No placeholders: "[Company Name]", "2026-xx-xx", "INSERT_URL", example.com.
22. No instructions to the editor left in comments ("<!-- verify this -->", "add sources here").

### Markup: `references/style-and-markup.md`
23. Use the target format's own markup (wikitext is not Markdown, plain text has no **).
24. Never leak tool citation tokens or internal structures (e.g. `【source】`, `turn0search1`, `:contentReference[...]`).
25. Don't reference categories, templates, tags or files that don't exist.

### Citations: `references/citations.md`
26. Open every link you cite. No dead or invented URLs.
27. Check DOIs and ISBNs. ISBN checksums can be computed.
28. Check that each DOI resolves to the paper you name.
29. Book citations get page numbers (or a link to the page), and the page must support the claim.
30. Use the citation syntax of the target correctly (reused refs, numbering, no ↩ characters).
31. Strip tracking parameters: `utm_source=chatgpt.com`, `utm_source=openai`, `referrer=grok.com`, etc.
32. Every reference listed is cited in the text, and every citation has a reference.

### Comments, replies and messages: `references/comments-and-summaries.md`
33. Don't quote policies, rules or guidelines you haven't checked, and don't invent shortcut names.
34. Don't paste banners or templates into a discussion just because you mention them.
35. Short replies don't get section headings.
36. Don't claim "I carefully reviewed" or "these are my own thoughts" as a defence.
37. Don't ask critics to list exactly what to fix as a way of deflecting.
38. Don't dismiss concerns as "unsubstantiated speculation".
39. Don't tell people to "focus on improving the content" instead of answering them.
40. No customer-service tone ("I appreciate your feedback and have carefully…").

### Edit summaries, commit messages and changelogs: `references/comments-and-summaries.md`
41. Don't assure readers the change "ensures neutrality and compliance".
42. Don't list what you preserved, retained or avoided. Say what changed.
43. Don't boast about adding "reliable, verifiable sources". Just say "added source for X".
44. Don't itemize parameter and template names with their markup.
45. Don't state the obvious, like "addressed reviewer feedback".

### Miscellaneous: `references/misc-and-historical.md`
46. Keep the voice consistent with the author's other writing. Don't hand over suddenly flawless prose that doesn't sound like them.
47. No notes to reviewers inside the content explaining why it deserves publication.
48. No fake status labels, badges or pre-filled review stamps.
49. Bios and About pages: no "Welcome to my page / About Me / My Interests / Let's Connect" template.
50. Don't mass-produce filler posts or edits to pump up counts.
51. Know the tics of the model you are: be concise and don't add broad-context padding.
52. Check for default bias (Western-centric examples, one-sided framing) and balance with sources.

### Historical signs (older models, still avoid): `references/misc-and-historical.md`
53. No promotional or travel-brochure tone ("nestled", "breathtaking", "rich heritage", "must-visit").
54. No knowledge-cutoff statements ("as of my last update").
55. No "Conclusion" or "In summary" sections, and no paragraphs that end by restating themselves.
56. No refusals or "as an AI language model" lines in the text.
57. Em dashes (—): use few or none. Prefer commas, colons, parentheses or full stops.
58. No abruptly cut-off text. Finish the piece, and check the ending survived copying.
59. Access dates in citations are the real date you checked the source.
60. Don't rotate synonyms to avoid repeating a word ("the singer… the artist… the vocalist"). Repeat the plain noun.

## What human writing tends to do instead
See `references/human-signs.md`. In short: plain "there is / it has", simple verbs (wrote, moved, used, died), definite statements when sourced ("was the first", "is the only"), normal qualifiers ("very", "perhaps", "tends to"), and the odd wordy phrase ("in order to"). Above all, specific details that could only be true of this subject.

## Arabic
Arabic text has its own AI-style phrases (يُعدّ، يلعب دوراً محورياً، في ظل، لا يقتصر… بل، شهادة على، تجدر الإشارة، في الختام، نسيج، رحلة، آفاق). The list and plain alternatives are in `references/language.md` under "Arabic". The checker flags them too.
