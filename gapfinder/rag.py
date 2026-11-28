"""Retrieval layer: parsing, chunking and BM25 search over the student's own material.

Nothing in this module calls a language model. It only reads, splits and ranks
the uploaded text, so every citation shown in the app can be traced back to a
real chunk of a real document.
"""
import math
import re
import unicodedata
from collections import Counter

STOPWORDS = set("""
a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has
have having he her here hers herself him himself his how i if in into is it its itself just me more
most my myself no nor not now of off on once only or other our ours ourselves out over own same she
should so some such than that the their theirs them themselves then there these they this those
through to too under until up very was we were what when where which while who whom why will with
you your yours yourself yourselves called known used uses using one two three many much may might
must shall would each every via per eg ie etc thus hence therefore however include includes including
""".split())

HEADING_RE = re.compile(
    r"^\s*(#{1,4}\s+.+|(chapter|unit|section|part|topic|module)\b.*|\d+(\.\d+)*[.)]?\s+[A-Z].{0,80})$",
    re.IGNORECASE,
)


def tokenize(text):
    # NFKC folds PDF ligatures ("ﬁ" -> "fi") and full-width characters, so "scientiﬁc" matches "scientific"
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    return [t for t in re.findall(r"[a-z0-9]+", text) if t not in STOPWORDS and len(t) > 1]


def stem(tok):
    for suf in ("ations", "ation", "ing", "ies", "es", "ed", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)]
    return tok


def terms(text):
    return [stem(t) for t in tokenize(text)]


def is_heading(line):
    s = line.strip()
    if not s or len(s) > 90 or not re.search(r"[A-Za-z]{2}", s):
        return False
    words = s.split()
    if HEADING_RE.match(s):
        # a numbered line is a list item, not a heading, when it reads like a sentence
        if re.match(r"^\d", s) and (len(words) > 8 or "," in s or s.endswith((".", "?", ";"))):
            return False
        return True
    # Title Case lines: two words or more (a lone "Yes" or "Earth" is a PDF line fragment), or one word in capitals
    if len(words) == 1:
        return s.isupper() and len(s) >= 5
    return len(words) <= 8 and not s.endswith((".", ",", ";", "?", ":")) and s[0].isupper() and s.istitle()


_VOWELS = set("aeiou")


def _unshift(word):
    """Some PDFs embed fonts whose letters come out shifted by 3 ('SUHGLFWLRQ' = 'prediction')."""
    out = []
    for ch in word:
        o = ord(ch)
        if 0x41 <= o <= 0x60 or ch in "ÀÁ":  # 'A'..'`' plus the ligature stand-ins seen for 'fi'/'fl'
            out.append({"À": "fi", "Á": "fl"}.get(ch) or chr(o + 29))  # 'S'(0x53) -> 'p'(0x70)
        else:
            out.append(ch)
    return "".join(out)


def _fix_shifted(text):
    def repl(m):
        w = m.group(0)
        cand = _unshift(w)
        letters = [c for c in cand.lower() if c.isalpha()]
        if len(letters) >= 5 and sum(c in _VOWELS for c in letters) / len(letters) >= 0.28 and cand.islower():
            return cand
        return w
    # long runs of capitals and [\]^ that never look like real acronyms
    fixed = re.sub(r"[A-Z\\\[\]\^_`ÀÁ]{6,}", repl, text)
    if fixed == text:
        return text

    # the passage uses the shifted font: decode its short words too ("ZKLFK" = which, "7KH" = The)
    def short(m):
        w = m.group(0)
        head = chr(ord(w[0]) + 29) if w[0].isdigit() else _unshift(w[0])
        cand = head + _unshift(w[1:])
        if re.fullmatch(r"[A-Za-z]+", cand) and cand[1:].islower() and any(c in _VOWELS | {"y"} for c in cand.lower()):
            return cand
        return w
    return re.sub(r"(?<![A-Za-z])[0-9A-Z\\\[\]ÀÁ][A-Z\\\[\]ÀÁ]{1,5}(?![A-Za-z\\\[\]])", short, fixed)


def clean_pdf_pages(raw_pages):
    """Drop running headers/footers repeated across pages and repair shifted-font words."""
    import unicodedata
    raw_pages = [(p, unicodedata.normalize("NFKC", t)) for p, t in raw_pages]
    if len(raw_pages) < 3:
        return [(p, _fix_shifted(t)) for p, t in raw_pages]
    from collections import Counter as _C
    seen = _C()
    for _, t in raw_pages:
        seen.update({re.sub(r"\d+", "#", l.strip()) for l in t.split("\n") if l.strip()})
    limit = max(3, int(len(raw_pages) * 0.3))
    repeated = {l for l, n in seen.items() if n >= limit and len(l) < 80}
    out = []
    for p, t in raw_pages:
        keep = [l for l in t.split("\n") if re.sub(r"\d+", "#", l.strip()) not in repeated]
        out.append((p, _fix_shifted("\n".join(keep))))
    return out


def clean_heading(line):
    return re.sub(r"^#+\s*", "", line.strip()).strip()


def split_pages(raw_pages):
    """raw_pages: list of (page_number_or_None, text)."""
    out = []
    for page, text in raw_pages:
        text = text.replace("\r", "")
        out.append((page, text))
    return out


def chunk_document(raw_pages, target_words=110):
    """Split a document into chunks that remember their heading path and page.

    Returns list of dicts: {section, page, text}.
    """
    chunks = []
    h1, h2 = None, None
    buf, buf_page = [], None

    def flush():
        nonlocal buf, buf_page
        text = " ".join(buf).strip()
        if len(text.split()) >= 8:
            section = " › ".join([h for h in (h1, h2) if h]) or "General"
            chunks.append({"section": section, "page": buf_page, "text": text})
        buf, buf_page = [], None

    for page, text in split_pages(raw_pages):
        for line in text.split("\n"):
            s = line.strip()
            if not s:
                if sum(len(b.split()) for b in buf) >= target_words * 0.6:
                    flush()
                continue
            if is_heading(s):
                flush()
                name = clean_heading(s)
                level1 = re.match(r"^(#\s|chapter|unit|part|module)", s, re.IGNORECASE) or re.match(r"^\d+[.)]?\s", s)
                if level1 and not re.match(r"^\d+\.\d+", s) and not s.startswith("##"):
                    h1, h2 = name, None
                else:
                    h2 = name
                continue
            if buf_page is None:
                buf_page = page
            buf.append(s)
            if sum(len(b.split()) for b in buf) >= target_words:
                flush()
    flush()
    return chunks


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(])", text.strip())
    return [p.strip() for p in parts if p.strip()]


class BM25:
    """Small, dependency-free BM25 index over chunk dicts (must have 'text' and 'section')."""

    def __init__(self, docs, k1=1.4, b=0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        self.tfs = []
        df = Counter()
        for d in docs:
            # section headings are indexed too, weighted x2, so "Photosynthesis" finds its section
            toks = terms(d["text"]) + terms(d.get("section", "")) * 2
            tf = Counter(toks)
            self.tfs.append((tf, len(toks)))
            df.update(tf.keys())
        n = max(len(docs), 1)
        self.avgdl = sum(l for _, l in self.tfs) / n if docs else 1
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query, k=4, filt=None):
        q = terms(query)
        if not q:
            return []
        scored = []
        for i, (tf, dl) in enumerate(self.tfs):
            if filt and not filt(self.docs[i]):
                continue
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf.get(t, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [dict(self.docs[i], score=round(s, 3)) for s, i in scored[:k]]


def read_upload(filename, data):
    """Return list of (page, text). PDFs keep page numbers for citations."""
    name = filename.lower()
    if name.endswith(".pdf"):
        import io
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return clean_pdf_pages([(i + 1, p.extract_text() or "") for i, p in enumerate(reader.pages)])
    for enc in ("utf-8", "latin-1"):
        try:
            import unicodedata
            return [(None, unicodedata.normalize("NFKC", data.decode(enc)))]
        except UnicodeDecodeError:
            continue
    return [(None, "")]


def split_past_paper(text):
    """Split a past paper into individual questions."""
    qs, cur = [], []
    for line in text.replace("\r", "").split("\n"):
        s = line.strip()
        if not s:
            continue
        if re.match(r"^(q(uestion)?\s*\d+|\d+)\s*[.):-]", s, re.IGNORECASE):
            if cur:
                qs.append(" ".join(cur))
            cur = [re.sub(r"^(q(uestion)?\s*\d+|\d+)\s*[.):-]\s*", "", s, flags=re.IGNORECASE)]
        elif cur:
            if re.match(r"^\(?[a-d][.)]\s", s, re.IGNORECASE):
                cur.append(s)
            else:
                cur.append(s)
    if cur:
        qs.append(" ".join(cur))
    return [re.sub(r"\[\s*\d+\s*marks?\s*\]", "", q, flags=re.IGNORECASE).strip() for q in qs if len(q.split()) >= 3]
