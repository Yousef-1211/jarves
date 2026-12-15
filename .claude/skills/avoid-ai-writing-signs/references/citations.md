# Citation rules (26–32)

Why this group matters: models produce citations that look right but don't exist or don't support the claim. One fabricated reference discredits a whole report. Verify every citation with a tool (open the page, resolve the DOI, search the book) before it goes in. If you can't verify it, don't cite it, and tell the user.

---

## Rule 26: Broken external links
**Sign:** Several dead links (404s, domains that don't exist) in a new document.
**Fix:** Open each URL. If it is dead, find the archived copy or a working source. Don't guess URL paths from a site's pattern. (Paywalled or library links that work for some readers are not "broken".)

## Rule 27: Invalid DOIs and ISBNs
**Sign:** ISBNs that fail their checksum, or DOIs that don't resolve.
**Fix:** Validate ISBN-10/13 checksums (the checker script does this) and resolve DOIs through doi.org or Crossref.

## Rule 28: DOIs that point to unrelated articles
**Sign:** A real, working DOI attached to an invented title or author, so it resolves to some other paper.
**Fix:** After resolving, confirm the title, authors, year and journal match what you wrote.

## Rule 29: Book citations without page numbers, or pages that don't support the claim
**Sign:** A general textbook cited with no page, or a page number that, when checked, says nothing about the claim.
**Fix:** Cite a specific page or section you have actually seen (Google Books, Internet Archive, or the user's copy). Otherwise use a source you can check.

## Rule 30: Wrong or unusual use of reference syntax
**Sign:** Broken reuse of named references, the same citation stuck after every sentence, numbering that doesn't match, `↩` back-link characters pasted from another site.
**Fix:** Follow the target's citation system. In the user's reports, that means their house style (e.g. one source number in parentheses at the end of the paragraph, references on their own page).

## Rule 31: Tracking parameters in URLs
**Sign:** `utm_source=chatgpt.com`, `utm_source=openai`, `utm_source=copilot.com`, `referrer=grok.com` added by AI search tools.
**Fix:** Strip all tracking query parameters (`utm_*`, `referrer=`, `fbclid`, `gclid`) from every URL.

## Rule 32: References listed but never cited (or cited but never defined)
**Sign:** A reference list with entries nobody points to, or in-text numbers with no matching entry.
**Fix:** Cross-check both ways before delivering. Every number maps to an entry, and every entry is used.
