# Words meant for the user that leak into the text (rules 19–22)

Why this group matters: a chatbot answers a person, so its output mixes the deliverable with talk to that person. When the whole response is pasted somewhere, the talk goes with it. The deliverable you produce must contain only the deliverable.

---

## Rule 19: Collaborative communication
**Sign:** "Certainly! Here's a draft…", "I hope this helps!", "Feel free to adjust…", "Let me know if you'd like me to…", "Here is a more neutral version:", notes to the requester inside the article or inside hidden comments.
**Fix:** Keep talk to the user in your chat reply, outside the file. The file starts with its first real word and ends with its last.

## Rule 20: Hedging disclaimers about sources and how to read them
The shape depends on the model generation. Avoid all of them:
- **20a, newest (mid-2026 on):** corrective framings: "this should be understood as symbolic rather than historical", "the available sources do not establish whether…", "not to be confused with…".
- **20b, 2024–2025:** "Specific details about X's early life are not publicly available", "No information was found in the provided sources about…".
- **20c, 2023–2024:** didactic notes: "It is important to note that…", "It's worth remembering that…", "Readers should consult a professional…".
**Fix:** If information is missing, leave the gap. Don't announce it. If a real scholarly dispute exists, report it with sources ("Historians disagree: Smith (2019) argues…, while…").

## Rule 21: Phrasal templates and placeholder text
**Sign:** Unfilled blanks: "[Company Name]", "[insert statistic]", "Dr. [Last Name]", or citations with:
- **21a, date placeholders:** "2025-xx-xx", "XX Month 2026" in date or access-date fields.
- **21b, URL placeholders:** `INSERT_SOURCE_URL`, `https://example.com/article`, `source1`.
**Fix:** Fill every blank with a verified value or remove the element. Search the final text for `[`, `xx`, `INSERT`, `example.com` before delivering.

## Rule 22: Editing instructions left in HTML comments or notes
**Sign:** `<!-- Add a reliable source here -->`, `<!-- Verify this date before publishing -->`, `<!-- Upload an image to Commons -->`, "(Note: replace with actual figures)".
**Fix:** Do the task yourself, or tell the user in chat what still needs doing. Never leave the to-do inside the deliverable.
