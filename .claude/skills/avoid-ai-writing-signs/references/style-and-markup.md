# Style rules (13–18) and markup rules (23–25)

Why this group matters: chat interfaces render Markdown, so models carry chat formatting habits into documents, wikis and forms where they look wrong or break.

---

## Style

### Rule 13: Title Case headings
**Sign:** "Early Life And Career", "Key Features Of The Platform".
**Fix:** Sentence case ("Early life and career"), unless the publication's style guide says otherwise.

### Rule 14: Overused bold
**Sign:** Bolded phrases scattered through prose for emphasis, or literal `**asterisks**` showing where bold didn't render.
**Fix:** Bold almost nothing in running text. Let sentence structure carry the emphasis. Check the target renders the markup you use.

### Rule 15: Inline-header vertical lists
**Sign:** Prose broken into bullets that each begin with a bold label and colon: "- **Innovation:** The company…", "- **Impact:** …".
**Fix:** Write paragraphs when the content is an argument or narrative. Keep lists for parallel, scannable items (specs, steps, references).

### Rule 16: Wrong heading levels
**Sign:** The article title repeated as a level-1 heading at the top of the body, skipped levels, or headings for two-sentence sections.
**Fix:** Follow the target's hierarchy. Merge tiny sections.

### Rule 17: Emoji in headings and lists
**Sign:** "🚀 Features", "✅ Benefits", emoji bullets in reports.
**Fix:** None in reports, articles, papers or formal email. For social posts, use them only if the brand voice already does, and sparingly.

### Rule 18: Curly quotes and apostrophes where straight ones are expected
**Sign:** “ ” ’ in wikitext, code, CSV, plain-text forms, or mixed curly and straight quotes in one document.
**Fix:** Match the medium and be consistent. (Typeset documents may properly use curly quotes. Mixing is the tell.)

---

## Markup

### Rule 23: Using Markdown where it doesn't belong
**Sign:** `**bold**`, `## Heading`, `[text](url)` in wikitext, plain-text email, SMS, forms or captions that don't render it.
**Fix:** Use the target's syntax ('''bold''' and == Heading == in wikitext, nothing in plain text).

### Rule 24: Leaked citation tokens and internal structure
**Sign:** Artefacts like `【4†source】`, `turn0search3`, `:contentReference[oaicite:2]{index=2}`, `[cite: 12]`, `citeturn0news1`, or JSON fragments in the text. This is an unambiguous sign.
**Fix:** Never copy these. Replace each with a real citation to the source it pointed to, or remove it.

### Rule 25: Non-existent categories, templates, tags or files
**Sign:** Categories, hashtags-as-taxonomy, templates or image files that don't exist on the target site.
**Fix:** Use only ones you have confirmed exist. When unsure, leave them out.
