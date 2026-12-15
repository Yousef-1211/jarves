#!/usr/bin/env python3
"""Flag likely "signs of AI writing" in a text file (English and Arabic).

Usage:
    python3 check_ai_signs.py FILE [FILE ...]
    python3 check_ai_signs.py - < draft.txt

Output: hits grouped by rule number (matching SKILL.md), with line numbers.
This is advisory. A hit is a prompt to look, not proof of a problem.
Exit code is 0 unless a file can't be read.
"""
import re
import sys
from collections import defaultdict

W = r"\b"

AI_VOCAB_EN = [
    "additionally", "boasts?", "bolster(?:ed|s|ing)?", "crucial", "delv(?:e|es|ed|ing)",
    "emphasi[sz]ing", "enduring", "garner(?:ed|s|ing)?", "intricate", "intricac(?:y|ies)",
    "interplay", "meticulous(?:ly)?", "pivotal", "underscor(?:e|es|ed|ing)", "tapestry",
    "testament", "vibrant", "align(?:s|ed)? with", "enhanc(?:e|es|ed|ing)", "foster(?:s|ed|ing)?",
    "highlighting", "showcas(?:e|es|ed|ing)", "landscape", "multifaceted", "leverag(?:e|es|ed|ing)",
    "prioriti[sz](?:e|es|ed|ing)", "quietly", "universally", "dependable", "echoed",
    "seamless(?:ly)?", "realm", "navigat(?:e|ing) the", "ever-evolving", "game-?changer",
    "unwavering", "commendable", "invaluable", "holistic", "nuanced", "robust",
]
AI_VOCAB_AR = [
    "يُعدّ", "يُعد", "يعد من", "تُعدّ", "تُعد", "تعتبر من", "يعتبر من", "دوراً محورياً", "دورا محوريا",
    "دوراً حيوياً", "دورا حيويا", "دوراً بارزاً", "في ظل", "شهادة على", "نسيج", "فسيفساء",
    "يسلط الضوء", "تسلط الضوء", "تسليط الضوء", "يجسد", "تجسد", "يعكس", "تعكس", "يعزز", "تعزز", "تعزيز",
    "تجدر الإشارة", "من الجدير بالذكر", "علاوة على ذلك", "بالإضافة إلى ذلك", "في الختام",
    "خلاصة القول", "ختاماً", "في عالم اليوم", "في عصرنا الحالي", "آفاق جديدة", "مستقبل واعد",
    "متعدد الأوجه", "حجر الزاوية", "ركيزة أساسية", "لا غنى عنه", "نتعمق", "نغوص", "بشكل ملحوظ",
    "رحلة", "محوري", "بلا شك", "في نهاية المطاف",
]

AR_VOCAB_RE = re.compile("|".join(re.escape(w) for w in sorted(AI_VOCAB_AR, key=len, reverse=True)))

PATTERNS = [
    # (rule, label, regex, flags)
    ("1", "significance/legacy puffery",
     r"\b(legacy|broader (?:trends?|context|significance)|enduring (?:impact|influence)|"
     r"plays? an? (?:vital|crucial|key|pivotal|significant|important) role|"
     r"(?:cultural|historical) significance|stands as a|indelible mark|"
     r"(?:reflects|represents|symboli[sz]es) (?:a |the )?(?:broader|wider|larger))\b", re.I),
    ("1a", "'sparked discussions/debates'",
     r"\b(sparked|prompted|fuel(?:l)?ed|shaped|ignited) (?:public |wider |broader |ongoing )?(discussions?|debates?|conversations?)\b", re.I),
    ("2", "notability via media coverage",
     r"\b(has been (?:featured|covered|profiled|recogni[sz]ed) (?:in|by)|widely (?:covered|reported|recogni[sz]ed|acclaimed)|"
     r"(?:major|leading|prominent) (?:national and international )?(?:publications|outlets|media))\b", re.I),
    ("2a", "identification in records/databases",
     r"\b(is (?:listed|documented|recorded|indexed) in (?:official|national|various|several)|official records and databases)\b", re.I),
    ("2b", "online presence",
     r"\b(active (?:social media|online) presence|maintains? an? (?:active|strong) (?:presence|following))\b", re.I),
    ("3", "superficial participle analysis",
     r",\s+(highlighting|underscoring|emphasi[sz]ing|reflecting|showcasing|demonstrating|illustrating|signaling|cementing|solidifying) (?:its|the|their|his|her|a)\b", re.I),
    ("4", "vague connection",
     r"\b((?:closely |deeply )?(?:associated|connected|linked|affiliated) with|has ties to|is involved with)\b", re.I),
    ("5", "vague attribution",
     r"\b(experts (?:say|argue|believe|note)|critics (?:have )?(?:praised|noted|argue)|many (?:consider|believe|regard|view)|"
     r"observers (?:note|say)|some (?:argue|say|believe)|it is (?:widely|generally) (?:believed|considered|regarded)|"
     r"widely regarded)\b", re.I),
    ("5", "vague attribution (AR)", r"(يرى الخبراء|يرى كثيرون|يعتبره الكثيرون|يرى المراقبون|يرى البعض|يشير المختصون)", 0),
    ("6", "challenges/future-prospects formula",
     r"\b(despite (?:its|their|his|her) [^.]{0,60}(?:faces?|faced) (?:several |numerous |various |a number of )?challenges|"
     r"future (?:prospects|outlook) (?:remain|look|appear)|(?:looks?|remains?) (?:bright|promising))\b", re.I),
    ("6", "challenges formula (AR)", r"(رغم .{0,60}يواجه .{0,20}تحديات|مستقبل(?:اً)? واعد|آفاق مستقبلية)", 0),
    ("9", "copula avoidance",
     r"\b(serves as|stands as|functions as|acts as a|marks (?:a|the) (?:significant|major|pivotal|new)|"
     r"represents a (?:significant|major|key|pivotal)|refers to (?:the|a) )\b", re.I),
    ("10", "negative parallelism",
     r"\b(not (?:just|only|merely|simply) [^.;]{1,80}?,? but|it'?s not (?:just |only )?[^.;]{1,60}?[,;—-]\s*it'?s|"
     r"isn'?t (?:just|only|about) [^.;]{1,60}?[,;—-]\s*it'?s|no [^,.]{1,25}, no [^,.]{1,25}, just|rather than)\b", re.I),
    ("10", "negative parallelism (AR)", r"(لا يقتصر|ليس مجرد|ليست مجرد|ليس فقط|ليست فقط|بدلاً من|بدلا من)", 0),
    ("19", "chat leftovers",
     r"(\bcertainly!|\bsure!|\bhere(?:'s| is) (?:a|an|the|your) (?:draft|version|article|revised|rewritten|summary)|"
     r"\bi hope this helps|\blet me know if|\bfeel free to|\bwould you like me to|\bhappy to help|\bgreat question)", re.I),
    ("19", "chat leftovers (AR)", r"(بالتأكيد!|إليك (?:المقال|النص|المسودة|نسخة)|أتمنى أن يكون هذا مفيداً|لا تتردد في|هل تريد(?:ني)? أن)", 0),
    ("20", "hedging disclaimer",
     r"\b((?:is|are) not (?:publicly )?(?:available|documented) in (?:the )?(?:available|provided|public)|not publicly available|"
     r"(?:it is|it's) (?:important|worth) (?:to note|noting|remembering)|should not be confused with|"
     r"(?:do|does) not (?:firmly |definitively |conclusively )?establish|should be (?:understood|read|treated|viewed) as [^.]{1,40} rather than)\b", re.I),
    ("20", "hedging disclaimer (AR)", r"(من المهم الإشارة|من المهم ملاحظة|لا تتوفر معلومات|غير متاحة للعامة|لا ينبغي الخلط)", 0),
    ("21", "placeholder", r"(\[(?:insert|add|your|company|name|date|source|link|url|citation|statistic|[A-Z][a-z]+ (?:Name|Here))[^\]]*\]|"
     r"\b20\d\d-(?:xx|XX)-(?:xx|XX)\b|INSERT_[A-Z_]+|\bexample\.com\b|\bsource\d\b|\bTBD\b|\bXX\b)", 0),
    ("22", "editing instruction in comment/note",
     r"(<!--[^>]*(?:add|verify|insert|replace|check|upload|cite|source)[^>]*-->|\((?:note|editor'?s note): (?:replace|add|verify|insert)[^)]*\))", re.I),
    ("24", "leaked citation token",
     r"(【[^】]*】|turn\d+(?:search|news|view|file)\d+|:contentReference\[|oaicite|\[cite:\s*\d+|citeturn)", re.I),
    ("30", "back-link arrow", r"↩", 0),
    ("31", "tracking parameter", r"(utm_[a-z]+=|referrer=grok\.com|[?&](?:fbclid|gclid)=)", re.I),
    ("33", "policy shortcut (verify it exists)", r"\bWP:[A-Z0-9]+", 0),
    ("36", "defensive effort claim",
     r"\b(i (?:have )?carefully (?:reviewed|considered|checked)|(?:reflects?|are) my own (?:thoughts|words|views)|only used ai to)\b", re.I),
    ("38", "dismissing as speculation", r"\b(unsubstantiated (?:speculation|claims|accusations)|rather than concrete evidence)\b", re.I),
    ("39", "'focus on improving the content'", r"\b(let'?s focus on|focus (?:on|instead on) (?:improving|the content))\b", re.I),
    ("40", "customer-service tone",
     r"\b(thank you for your (?:valuable )?(?:feedback|input|patience)|i appreciate your (?:feedback|concerns?|input)|"
     r"i apologi[sz]e for any (?:confusion|inconvenience))\b", re.I),
    ("41", "compliance assurance",
     r"\b(to ensure (?:neutrality|compliance|verifiability|accuracy|a neutral)|in (?:line|compliance|accordance) with (?:wikipedia'?s? )?(?:policies|guidelines)|"
     r"neutral(?:,)? encyclopedic tone)\b", re.I),
    ("42", "preserved/retained/avoided",
     r"\b(while (?:preserving|retaining|maintaining|keeping) (?:all |the )?(?:key |original |existing )?(?:information|content|meaning|citations)|"
     r"avoid(?:ed|ing) (?:promotional|peacock|weasel|unsourced))\b", re.I),
    ("43", "citation boasting", r"\b(reliable,? (?:independent,? )?(?:and )?(?:verifiable|secondary) sources|strengthen(?:ed|s)? notability)\b", re.I),
    ("45", "reviewer-feedback statement", r"\b(address(?:ed|ing)? (?:the )?reviewer'?s? (?:feedback|comments|concerns))\b", re.I),
    ("49", "canned profile headings",
     r"^(?:#+\s*|==+\s*)?(welcome to my (?:user )?page|about me|my interests|how i contribute|let'?s connect|let'?s collaborate)\b", re.I | re.M),
    ("53", "promotional language",
     r"\b(nestled|breathtaking|stunning|must-visit|rich (?:cultural )?heritage|renowned|world-class|hidden gem|"
     r"in the heart of|state-of-the-art|cutting-edge|unparalleled|exquisite)\b", re.I),
    ("53", "promotional language (AR)", r"(يتربع|خلاب|خلابة|يزخر|وجهة لا تفوت|وجهة لا تُفوَّت|منقطع النظير|عريق)", 0),
    ("54", "knowledge-cutoff statement",
     r"\b(as of my (?:last|latest) (?:knowledge |training )?(?:update|cutoff)|my knowledge cutoff|i don'?t have (?:access to )?(?:real-time|information after))\b", re.I),
    ("54", "knowledge-cutoff (AR)", r"(آخر تحديث لمعلوماتي|حدود معرفتي|لا أملك معلومات حديثة)", 0),
    ("55", "summary/conclusion ending",
     r"(^(?:#+\s*|==+\s*)?(?:conclusion|in conclusion|summary|final thoughts)\b|\b(?:in conclusion|in summary|overall|ultimately),\s)", re.I | re.M),
    ("56", "refusal / AI self-reference", r"\b(as an ai(?: language model)?|i'?m (?:sorry|unable),? but i (?:can'?t|cannot))\b", re.I),
    ("56", "refusal (AR)", r"(بصفتي (?:نموذج|ذكاء)|كنموذج لغوي)", 0),
]

STIFF_SYNONYMS = r"\b(utili[sz](?:e|es|ed|ing)|commenc(?:e|ed|es)|facilitat(?:e|ed|es)|endeavou?r(?:ed|s)?|authored|relocated|passed away)\b"

HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s+(.+?)\s*#*\s*$|={2,6}\s*(.+?)\s*={2,6}\s*$)")
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]")
SMALL_WORDS = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "by", "with", "from", "as", "but", "nor", "vs"}
THREE_LIST = re.compile(r"\b[\w-]+(?: [\w-]+){0,2}, [\w-]+(?: [\w-]+){0,2},? (?:and|or) [\w-]+", re.I)
THREE_LIST_AR = re.compile(r"[؀-ۿ]+(?: [؀-ۿ]+){0,2}، [؀-ۿ]+(?: [؀-ۿ]+){0,2}،? و[؀-ۿ]+")
ISBN_RE = re.compile(r"ISBN(?:-1[03])?:?\s*([0-9Xx][0-9Xx\- ]{8,16}[0-9Xx])")


def isbn_ok(raw):
    s = re.sub(r"[^0-9Xx]", "", raw).upper()
    if len(s) == 10:
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        return total % 11 == 0
    if len(s) == 13 and s.isdigit():
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s))
        return total % 10 == 0
    return False


def is_title_case(text):
    words = re.findall(r"[A-Za-z][A-Za-z'’-]*", text)
    content = [w for w in words if w.lower() not in SMALL_WORDS]
    if len(content) < 3:
        return False
    caps = sum(1 for w in content if w[0].isupper())
    return caps == len(content) and any(w[0].isupper() for w in words[1:])


def check(text):
    hits = defaultdict(list)
    lines = text.splitlines()

    def add(rule, label, lineno, snippet):
        hits[(rule, label)].append((lineno, snippet.strip()[:90]))

    for i, line in enumerate(lines, 1):
        for word in AI_VOCAB_EN:
            for m in re.finditer(W + word + W, line, re.I):
                add("8", "AI vocabulary", i, m.group(0))
        for m in AR_VOCAB_RE.finditer(line):
            add("8", "AI vocabulary (AR)", i, m.group(0))
        for rule, label, rx, flags in PATTERNS:
            for m in re.finditer(rx, line, flags):
                add(rule, label, i, m.group(0))
        for m in re.finditer(STIFF_SYNONYMS, line, re.I):
            add("H", "stiff synonym (prefer plain verb)", i, m.group(0))

        h = HEADING_RE.match(line)
        if h:
            title = (h.group(1) or h.group(2) or "").strip()
            if is_title_case(title):
                add("13", "Title Case heading", i, title)
            if EMOJI_RE.match(title):
                add("17", "emoji in heading", i, title)
            if re.search(r"\b(awards and recognition|recognition|legacy and impact|challenges and (?:future|prospects)|future prospects)\b", title, re.I):
                add("7/6", "stock heading", i, title)
        if re.match(r"^\s*[-*•]\s*" + EMOJI_RE.pattern, line):
            add("17", "emoji bullet", i, line)
        if re.match(r"^\s*[-*•]\s*\*\*[^*]{1,40}:\*\*|^\s*[-*•]\s*\*\*[^*]{1,40}\*\*:", line):
            add("15", "inline-header list item", i, line)
        bold = len(re.findall(r"\*\*[^*]+\*\*|'''[^']+'''", line))
        if bold >= 3 and not line.lstrip().startswith(("-", "*", "|", "#")):
            add("14", f"heavy bold in prose ({bold} spans)", i, line)
        if re.search(r"[“”‘’]", line) and re.search(r"[\"']", line):
            add("18", "mixed curly and straight quotes", i, line)
        for m in ISBN_RE.finditer(line):
            if not isbn_ok(m.group(1)):
                add("27", "ISBN fails checksum", i, m.group(0))
        if re.search(r"(?<![.!?\"'”)\]:;،؟…])\s*$", line) and i == len(lines) and len(line.split()) > 6:
            add("58", "text may end abruptly (no final punctuation)", i, line[-60:])

    words = max(1, len(re.findall(r"\w+", text)))
    dashes = text.count("—")
    if dashes:
        per_k = dashes * 1000 / words
        add("57", f"em dashes: {dashes} ({per_k:.1f} per 1000 words; aim for 0-1 per page)",
            0, "")
    triples = len(THREE_LIST.findall(text)) + len(THREE_LIST_AR.findall(text))
    if triples and triples * 1000 / words > 4:
        add("12", f"many 'X, Y and Z' triplets: {triples} ({triples * 1000 / words:.1f} per 1000 words)", 0, "")
    vocab_n = len(hits.get(("8", "AI vocabulary"), [])) + len(hits.get(("8", "AI vocabulary (AR)"), []))
    if vocab_n:
        add("8", f"AI-vocabulary density: {vocab_n * 1000 / words:.1f} per 1000 words", 0, "")
    return hits, words


def rule_key(k):
    m = re.match(r"(\d+)", k[0])
    return (int(m.group(1)) if m else 999, k[0], k[1])


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    status = 0
    for path in argv[1:]:
        try:
            text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
        except OSError as e:
            print(f"cannot read {path}: {e}")
            status = 1
            continue
        hits, words = check(text)
        name = "stdin" if path == "-" else path
        total = sum(len(v) for k, v in hits.items() if v and v[0][0] != 0)
        print(f"== {name}: {words} words, {total} line hits in {len(hits)} groups ==")
        if not hits:
            print("No signs flagged.")
        for key in sorted(hits, key=rule_key):
            rule, label = key
            items = hits[key]
            line_items = [x for x in items if x[0] != 0]
            if not line_items:
                print(f"[rule {rule}] {label}")
                continue
            print(f"[rule {rule}] {label}: {len(line_items)}")
            for lineno, snip in line_items[:8]:
                print(f"    line {lineno}: {snip}")
            if len(line_items) > 8:
                print(f"    ... {len(line_items) - 8} more")
        print()
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
