"""Core diagnosis loop: topic map -> quiz -> evaluation -> gap report -> revision plan.

Retrieval (rag.py) picks the evidence. Generation (llm.py) only ever sees that
evidence. Scoring, gap classification and planning are deterministic code, so
the diagnosis is measurable and reproducible rather than a model's opinion.
"""
import json
import math
import random
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import db
import llm
import rag

MATERIAL_TYPES = ("notes", "textbook")
WEAK, STRONG = 0.5, 0.8


def strip_md(text):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text)


# --------------------------------------------------------------------------- ingestion

def ingest(con, uid, title, doc_type, raw_pages):
    cur = con.execute("INSERT INTO documents(user_id,title,doc_type) VALUES(?,?,?)", (uid, title, doc_type))
    doc_id = cur.lastrowid
    full_text = "\n".join(t for _, t in raw_pages)
    if doc_type == "past_paper":
        for q in rag.split_past_paper(full_text):
            con.execute("INSERT INTO past_questions(user_id,doc_id,text) VALUES(?,?,?)", (uid, doc_id, q))
    else:
        for c in rag.chunk_document(raw_pages):
            con.execute("INSERT INTO chunks(user_id,doc_id,section,page,text) VALUES(?,?,?,?,?)",
                        (uid, doc_id, c["section"], c["page"], c["text"]))
    if doc_type == "syllabus":
        build_topic_map(con, uid, full_text)
    map_past_questions(con, uid)
    return doc_id


def material_chunks(con, uid):
    rows = db.rows(con, """SELECT c.id, c.section, c.page, c.text, d.title, d.doc_type FROM chunks c
                           JOIN documents d ON d.id=c.doc_id WHERE c.user_id=? AND d.doc_type IN ('notes','textbook')""", uid)
    if not rows:  # fall back to any non-syllabus text the student gave us
        rows = db.rows(con, """SELECT c.id, c.section, c.page, c.text, d.title, d.doc_type FROM chunks c
                               JOIN documents d ON d.id=c.doc_id WHERE c.user_id=? AND d.doc_type!='syllabus'""", uid)
    for r in rows:
        # "Textbook Ch.6 › 6.1 Photosynthesis": the document, then the most specific heading
        r["cite"] = f"{r['title']} › {r['section'].split(' › ')[-1]}" + (f" (p.{r['page']})" if r["page"] else "")
    return rows


def topic_query(t):
    kws = json.loads(t["keywords"] or "[]") if isinstance(t.get("keywords"), str) else (t.get("keywords") or [])
    return f"{t['name']} {t['name']} " + " ".join(kws)


# --------------------------------------------------------------------------- topic map

def heuristic_syllabus(text):
    units, unit = [], None
    for line in text.replace("\r", "").split("\n"):
        s = line.strip()
        if not s:
            continue
        if re.match(r"^(#\s*)?(unit|chapter|module|part|section)\b", s, re.I) or s.startswith("# "):
            name = re.sub(r"^#+\s*", "", s)
            unit = {"unit": name, "topics": []}
            units.append(unit)
            continue
        m = re.match(r"^([-*•–]|\d+(\.\d+)+|\(?[a-z]\)|\d+[.)])\s*(.+)$", s)
        body = m.group(3) if m else s
        if unit is None:
            if not m:  # a title line before any unit
                continue
            unit = {"unit": "Syllabus", "topics": []}
            units.append(unit)
        name, _, subs = body.partition(":")
        name = name.strip().rstrip(".")
        if not name or len(name.split()) > 12:
            continue
        kws = [k.strip().rstrip(".") for k in re.split(r"[,;]", subs) if k.strip()]
        unit["topics"].append({"name": name, "keywords": kws})
    return [u for u in units if u["topics"]]


def build_topic_map(con, uid, syllabus_text):
    parsed = llm.parse_syllabus(syllabus_text)
    units = parsed.get("units") if isinstance(parsed, dict) else None
    if not units or not any(u.get("topics") for u in units):
        units = heuristic_syllabus(syllabus_text)
    old = {r["name"].lower(): r["id"] for r in db.rows(con, "SELECT id,name FROM topics WHERE user_id=?", uid)}
    pos = 0
    keep = set()
    for u in units:
        for t in u.get("topics", []):
            name = str(t.get("name", "")).strip()
            if not name:
                continue
            kws = [str(k) for k in t.get("keywords", [])][:10]
            pos += 1
            if name.lower() in old:  # keep ids so quiz history survives a re-upload
                tid = old[name.lower()]
                con.execute("UPDATE topics SET unit=?,keywords=?,position=? WHERE id=?",
                            (u.get("unit", ""), db.dumps(kws), pos, tid))
            else:
                tid = con.execute("INSERT INTO topics(user_id,unit,name,keywords,position) VALUES(?,?,?,?,?)",
                                  (uid, u.get("unit", ""), name, db.dumps(kws), pos)).lastrowid
            keep.add(tid)
    for name, tid in old.items():
        if tid not in keep:
            con.execute("DELETE FROM topics WHERE id=?", (tid,))


def rag_clean(text):
    import unicodedata
    return strip_md(rag._fix_shifted(unicodedata.normalize("NFKC", text)))


GENERIC_HEADINGS = {"general", "introduction", "summary", "contents", "references", "exercises", "questions",
                    "conclusion", "explanation", "example", "examples", "notes", "key principles"}


def topics_from_notes(con, uid, doc_ids=None):
    """No syllabus? Build the topic map from the notes' own section headings.

    Each distinct heading that holds real content becomes a topic; its keywords are the terms
    that set its passages apart from the rest of the document (highest IDF among its frequent words).
    """
    q = """SELECT c.id, c.section, c.text, d.id AS doc_id, d.title FROM chunks c JOIN documents d ON d.id=c.doc_id
           WHERE c.user_id=? AND d.doc_type IN ('notes','textbook')"""
    rows = db.rows(con, q, uid)
    if doc_ids:
        rows = [r for r in rows if r["doc_id"] in set(doc_ids)]
    if not rows:
        raise ValueError("Upload notes or a textbook chapter first.")
    idf = rag.BM25(rows).idf
    by_doc = defaultdict(lambda: defaultdict(list))
    for r in rows:
        head = r["section"].split(" › ")[-1].strip()
        head = re.sub(r"\s*\(\d+\s*periods?\)\s*$", "", re.sub(r"\s+", " ", head), flags=re.I)
        by_doc[r["title"]][head].append(r["text"])
    lines = []
    for title, sections in by_doc.items():
        lines.append(f"Unit: {re.sub(r'[._-]+', ' ', re.sub(r'.(pdf|txt|md)$', '', title, flags=re.I)).strip()}")
        for head, texts in sections.items():
            words = len(" ".join(texts).split())
            if (head.lower() in GENERIC_HEADINGS or words < 60 or len(head) < 4 or not re.search(r"[a-z]", head)
                    or not rag.is_heading(head)):
                continue
            # keywords: whole words (not stems) that are frequent here and rare elsewhere in the notes
            tf = Counter(t for t in rag.tokenize(rag_clean(" ".join(texts))) if len(t) > 3 and t.isalpha())
            kws = sorted(tf, key=lambda t: -(tf[t] * idf.get(rag.stem(t), 0)))[:5]
            name = re.sub(r"^(step\s*\d+\s*[:.-]\s*)", "", head, flags=re.I).strip(" :-") or head
            lines.append(f"- {name}: {', '.join(kws)}")
    if not any(l.startswith("- ") for l in lines):
        raise ValueError("Couldn't find clear section headings in these notes. Upload or paste a syllabus instead.")
    text = "\n".join(lines)
    # deterministic: headings are the student's own, so no model is needed (and none can invent topics)
    units = heuristic_syllabus(text)
    old = {r["name"].lower(): r["id"] for r in db.rows(con, "SELECT id,name FROM topics WHERE user_id=?", uid)}
    keep, pos = set(), 0
    for u in units:
        for t in u["topics"]:
            pos += 1
            if t["name"].lower() in old:
                tid = old[t["name"].lower()]
                con.execute("UPDATE topics SET unit=?,keywords=?,position=? WHERE id=?", (u["unit"], db.dumps(t["keywords"]), pos, tid))
            else:
                tid = con.execute("INSERT INTO topics(user_id,unit,name,keywords,position) VALUES(?,?,?,?,?)",
                                  (uid, u["unit"], t["name"], db.dumps(t["keywords"]), pos)).lastrowid
            keep.add(tid)
    for tid in set(old.values()) - keep:
        con.execute("DELETE FROM topics WHERE id=?", (tid,))
    map_past_questions(con, uid)
    return pos


def topics(con, uid):
    return db.rows(con, "SELECT * FROM topics WHERE user_id=? ORDER BY position", uid)


def topic_evidence(con, uid, k=4):
    """Retrieve each topic's supporting passages from the material. Returns {topic_id: [chunks]}."""
    mats = material_chunks(con, uid)
    if not mats:
        return {}
    index = rag.BM25(mats)
    out = {}
    for t in topics(con, uid):
        hits = index.search(topic_query(t), k=k)
        # drop weak tail matches so one topic's questions never come from another topic's section
        hits = [h for h in hits if h["score"] >= 0.55 * hits[0]["score"]] if hits else []
        # if a section heading names this topic, that section is the authoritative source
        name = _norm(t["name"])
        exact = [h for h in hits if name and name in _norm(h["section"])]
        out[t["id"]] = exact or hits
    return out


def map_past_questions(con, uid):
    ts = topics(con, uid)
    if not ts:
        return
    ev = topic_evidence(con, uid, k=3)
    docs = []
    for t in ts:
        ctx = " ".join(c["text"] for c in ev.get(t["id"], []))[:1500]
        docs.append({"tid": t["id"], "section": topic_query(t) * 2, "text": ctx})
    index = rag.BM25(docs)
    for q in db.rows(con, "SELECT id,text FROM past_questions WHERE user_id=?", uid):
        hit = index.search(q["text"], k=1)
        tid, score = (hit[0]["tid"], hit[0]["score"]) if hit else (None, 0)
        con.execute("UPDATE past_questions SET topic_id=?, match_score=? WHERE id=?", (tid, score, q["id"]))
    con.execute("""UPDATE topics SET exam_freq=(SELECT COUNT(*) FROM past_questions p WHERE p.topic_id=topics.id)
                   WHERE user_id=?""", (uid,))


def topic_map(con, uid):
    ev = topic_evidence(con, uid, k=3)
    pq = defaultdict(list)
    for q in db.rows(con, "SELECT id,text,topic_id,match_score FROM past_questions WHERE user_id=?", uid):
        pq[q["topic_id"]].append(q)
    units = []
    for t in topics(con, uid):
        if not units or units[-1]["unit"] != t["unit"]:
            units.append({"unit": t["unit"], "topics": []})
        units[-1]["topics"].append({
            "id": t["id"], "name": t["name"], "keywords": json.loads(t["keywords"] or "[]"),
            "exam_freq": t["exam_freq"],
            "sources": [{"id": c["id"], "cite": c["cite"], "score": c["score"]} for c in ev.get(t["id"], [])],
            "past_questions": pq.get(t["id"], []),
        })
    unmapped = pq.get(None, [])
    return {"units": units, "unmapped_past_questions": unmapped}


# --------------------------------------------------------------------------- mastery & gaps

def topic_stats(con, uid):
    """Recency-weighted mastery per topic from every submitted quiz."""
    quiz_ids = [r["id"] for r in db.rows(con, "SELECT id FROM quizzes WHERE user_id=? AND submitted=1 ORDER BY id", uid)]
    order = {q: i for i, q in enumerate(quiz_ids)}
    by_topic = defaultdict(list)
    for r in db.rows(con, "SELECT * FROM topic_results WHERE user_id=?", uid):
        if r["quiz_id"] in order:
            by_topic[r["topic_id"]].append(r)
    stats = {}
    n = len(quiz_ids)
    for tid, rs in by_topic.items():
        rs.sort(key=lambda r: order[r["quiz_id"]])
        wc = wt = 0.0
        for r in rs:
            w = 0.5 ** (n - 1 - order[r["quiz_id"]])  # latest attempt counts most
            wc += w * r["correct"]
            wt += w * r["total"]
        latest = rs[-1]
        missed = Counter()
        for r in rs[-2:]:
            missed.update(json.loads(r["missed_concepts"] or "[]"))
        stats[tid] = {
            "mastery": wc / wt if wt else None,
            "correct": sum(r["correct"] for r in rs), "total": sum(r["total"] for r in rs),
            "attempts": len(rs),
            "latest": {"correct": latest["correct"], "total": latest["total"]},
            "previous": ({"correct": rs[-2]["correct"], "total": rs[-2]["total"]} if len(rs) > 1 else None),
            "missed": [c for c, _ in missed.most_common(4)],
            "history": [{"quiz_id": r["quiz_id"], "pct": round(100 * r["correct"] / r["total"])} for r in rs if r["total"]],
        }
    return stats


def fmt(x):
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def gap_report(con, uid):
    ts = topics(con, uid)
    st = topic_stats(con, uid)
    max_freq = max([t["exam_freq"] for t in ts] + [1])
    out = []
    for t in ts:
        s = st.get(t["id"])
        exam_w = t["exam_freq"] / max_freq
        if not s or s["mastery"] is None:
            status, mastery = "untested", None
            reason = "Not tested yet - take a diagnostic quiz to find out where you stand."
            eff = 0.4  # unknown: assume shaky so it is scheduled, but below known weak topics
        else:
            mastery = s["mastery"]
            eff = mastery
            status = "weak" if mastery < WEAK else "medium" if mastery < STRONG else "strong"
            L = s["latest"]
            reason = f"You got {fmt(L['correct'])} of {L['total']} right on your latest attempt"
            if s["attempts"] > 1:
                reason += f" ({fmt(s['correct'])} of {s['total']} across {s['attempts']} attempts)"
            if s["missed"] and status != "strong":
                reason += f"; mostly missed: {', '.join(s['missed'])}"
            elif status == "strong":
                reason += "; solid understanding"
            if s["previous"] and s["previous"]["total"]:
                prev = s["previous"]["correct"] / s["previous"]["total"]
                now = L["correct"] / L["total"] if L["total"] else 0
                if now - prev >= 0.2:
                    reason += f". Improved from {round(prev * 100)}% to {round(now * 100)}%"
                elif prev - now >= 0.2:
                    reason += f". Dropped from {round(prev * 100)}% to {round(now * 100)}%"
            reason += "."
        if t["exam_freq"]:
            reason += f" Appears in {t['exam_freq']} past-paper question{'s' if t['exam_freq'] != 1 else ''}."
        priority = round((1 - eff) * 0.65 + exam_w * 0.35, 3)
        out.append({
            "topic_id": t["id"], "topic": t["name"], "unit": t["unit"], "status": status,
            "mastery": None if mastery is None else round(mastery * 100),
            "exam_freq": t["exam_freq"], "priority": priority, "reason": reason,
            "missed_concepts": (s or {}).get("missed", []), "attempts": (s or {}).get("attempts", 0),
        })
    out.sort(key=lambda r: -r["priority"])
    counts = Counter(r["status"] for r in out)
    return {"topics": out, "summary": dict(counts)}


# --------------------------------------------------------------------------- quiz generation

def key_terms(chunk_text):
    bold = re.findall(r"\*\*(.+?)\*\*", chunk_text)
    out = []
    for b in (b.strip() for b in bold):
        if not 1 <= len(b.split()) <= 4:
            continue
        if b[:1].isupper() and b[1:2].islower() and "'" not in b:  # "Veins" at sentence start -> "veins"
            b = b[0].lower() + b[1:]
        out.append(b)
    return out


def fallback_terms(text, idf):
    words = re.findall(r"\b[A-Za-z][A-Za-z-]{5,}\b", text)
    cands = [w for w in set(words) if w.lower() not in rag.STOPWORDS]
    cands.sort(key=lambda w: -idf.get(rag.stem(w.lower()), 0))
    return cands[:6]


def offline_questions(spec, all_chunks, rng, used):
    """Grounded fill-in-the-blank MCQs built directly from retrieved sentences."""
    idf = rag.BM25(all_chunks).idf if all_chunks else {}
    pool = []
    for c in all_chunks:
        pool += key_terms(c["text"]) or fallback_terms(strip_md(c["text"]), idf)
    pool = list(dict.fromkeys(pool))
    cands = []
    for c in spec["chunks"]:
        terms_here = key_terms(c["text"]) or fallback_terms(strip_md(c["text"]), idf)
        for sent in rag.split_sentences(c["text"]):
            plain = strip_md(sent)
            n = len(plain.split())
            if not (7 <= n <= 45):
                continue
            for term in terms_here:
                if re.search(r"\b" + re.escape(term) + r"\b", plain, re.I) and (plain, term) not in used:
                    cands.append((c, plain, term))
    rng.shuffle(cands)
    out, seen_sent = [], set()
    for c, plain, term in cands:
        if len(out) >= spec["count"]:
            break
        if plain in seen_sent:
            continue
        distract = [p for p in pool if p.lower() != term.lower() and not re.search(re.escape(p), plain, re.I)]
        # prefer distractors of similar length and shape
        distract.sort(key=lambda p: (abs(len(p.split()) - len(term.split())), rng.random()))
        distract = distract[:3]
        if len(distract) < 3:
            continue
        answer = term[0].upper() + term[1:] if plain.lower().startswith(term.lower()) else term
        stem_ = re.sub(r"\b" + re.escape(term) + r"\b", "_____", plain, count=1, flags=re.I)
        opts = [answer] + distract
        rng.shuffle(opts)
        seen_sent.add(plain)
        used.add((plain, term))
        out.append({
            "topic_id": spec["topic_id"], "type": "mcq",
            "question": f"Fill in the blank: {stem_}", "options": opts, "answer": answer,
            "concept": term.lower(), "passage_id": c["id"], "evidence": plain,
        })
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def validate_generated(qs, specs):
    """Keep only questions that cite a passage we actually retrieved for that topic."""
    by_topic = {s["topic_id"]: s for s in specs}
    ok = []
    for q in qs or []:
        try:
            spec = by_topic.get(int(q.get("topic_id")))
            pid = int(q.get("passage_id"))
        except (TypeError, ValueError):
            continue
        if not spec or pid not in {c["id"] for c in spec["chunks"]} or not q.get("question"):
            continue
        if q.get("type") == "mcq":
            opts = [str(o) for o in (q.get("options") or [])]
            match = [o for o in opts if _norm(o) == _norm(q.get("answer"))]
            if len(opts) != 4 or len(match) != 1:
                continue
            q["options"], q["answer"] = opts, match[0]
        elif q.get("type") != "short":
            continue
        q["topic_id"], q["passage_id"] = spec["topic_id"], pid
        ok.append(q)
    return ok


def allocate(con, uid, max_q=12):
    report = gap_report(con, uid)["topics"]
    first = not db.row(con, "SELECT 1 FROM quizzes WHERE user_id=? AND submitted=1", uid)
    alloc = []
    for r in report:  # already sorted by priority
        n = 1 if first else {"weak": 2, "untested": 2, "medium": 1, "strong": 1}[r["status"]]
        alloc.append([r, n])
    if first:  # spare diagnostic questions go to the most exam-frequent topics
        spare = max_q - len(alloc)
        for a in sorted(alloc, key=lambda a: -a[0]["exam_freq"]):
            if spare <= 0:
                break
            a[1] += 1
            spare -= 1
    if not first:  # strong topics only get an occasional spot-check
        strong = [a for a in alloc if a[0]["status"] == "strong"]
        for a in strong[1:]:
            a[1] = 0
    total, out = 0, []
    for r, n in alloc:
        n = min(n, max_q - total)
        if n > 0:
            out.append((r, n))
            total += n
    return out


def create_quiz(con, uid, max_q=15):
    ts = {t["id"]: t for t in topics(con, uid)}
    if not ts:
        raise ValueError("Upload a syllabus first so the topic map exists.")
    ev = topic_evidence(con, uid, k=4)
    if not any(ev.values()):
        raise ValueError("Upload notes or textbook chapters so questions can be grounded in them.")
    specs = []
    for r, n in allocate(con, uid, max_q):
        chunks = [dict(c, text=strip_md(c["text"])) for c in ev.get(r["topic_id"], [])]
        if chunks:
            specs.append({"topic_id": r["topic_id"], "topic": r["topic"], "count": n, "chunks": chunks,
                          "raw": ev[r["topic_id"]]})
    chunk_by_id = {c["id"]: c for s in specs for c in s["raw"]}

    questions, mode = [], "offline"
    if llm.available():
        gen = validate_generated(llm.generate_questions(
            [{k: s[k] for k in ("topic_id", "topic", "count", "chunks")} for s in specs],
            n_short=1 if len(specs) >= 3 else 0), specs)
        if gen:
            questions, mode = gen, llm.mode()
    # top up any topic the model under-served (or everything, offline)
    have = Counter(q["topic_id"] for q in questions)
    used = set()
    for old in db.rows(con, "SELECT questions FROM quizzes WHERE user_id=?", uid):
        for q in json.loads(old["questions"]):
            used.add((q.get("evidence"), q.get("concept")))
    rng = random.Random()
    all_mat = material_chunks(con, uid)
    for s in specs:
        missing = s["count"] - have[s["topic_id"]]
        if missing > 0:
            questions += offline_questions(dict(s, count=missing, chunks=s["raw"]), all_mat, rng, used)
    if not questions:
        raise ValueError("Could not build grounded questions from the uploaded material.")

    for i, q in enumerate(questions):
        c = chunk_by_id[q["passage_id"]]
        q["id"] = i + 1
        q["topic"] = ts[q["topic_id"]]["name"]
        q["citation"] = c["cite"]
        q["passage"] = strip_md(c["text"])
    qid = con.execute("INSERT INTO quizzes(user_id,questions,mode) VALUES(?,?,?)",
                      (uid, db.dumps(questions), mode)).lastrowid
    return public_quiz(qid, questions, mode)


def public_quiz(qid, questions, mode):
    hide = ("answer", "evidence", "passage")
    return {"quiz_id": qid, "mode": mode,
            "questions": [{k: v for k, v in q.items() if k not in hide} for q in questions]}


# --------------------------------------------------------------------------- evaluation

def keyword_grade(model_answer, student):
    want = set(rag.terms(model_answer))
    got = set(rag.terms(student or ""))
    if not want:
        return 0
    r = len(want & got) / len(want)
    return 1 if r >= 0.6 else 0.5 if r >= 0.3 else 0


def evaluate_one(q, given):
    passage = {"id": q["passage_id"], "cite": q["citation"], "text": q["passage"]}
    if q["type"] == "mcq":
        correct = _norm(given) == _norm(q["answer"])
        score = 1.0 if correct else 0.0
        expl = llm.explain_mcq(q["question"], given or "(no answer)", q["answer"], passage) if llm.available() else None
        if not expl:
            if correct:
                expl = f"Correct. The source says: “{q['evidence']}”"
            else:
                expl = (f"Not quite - you chose “{given or 'nothing'}”, but the answer is "
                        f"“{q['answer']}”. The source says: “{q['evidence']}”")
    else:
        g = llm.grade_short(q["question"], q["answer"], given, passage) if llm.available() else None
        if g and g.get("score") in (0, 0.5, 1, "0", "0.5", "1"):
            score, expl = float(g["score"]), g.get("feedback", "")
        else:
            score = float(keyword_grade(q["answer"], given))
            expl = f"Model answer: {q['answer']} (from: “{q['evidence']}”)"
        correct = score == 1
    return {"id": q["id"], "topic_id": q["topic_id"], "topic": q["topic"], "type": q["type"],
            "question": q["question"], "options": q.get("options"), "given": given, "answer": q["answer"],
            "correct": correct, "score": score, "explanation": expl, "citation": q["citation"],
            "evidence": q.get("evidence"), "concept": q.get("concept")}


def submit_quiz(con, uid, quiz_id, answers):
    qz = db.row(con, "SELECT * FROM quizzes WHERE id=? AND user_id=?", quiz_id, uid)
    if not qz:
        raise ValueError("Quiz not found")
    if qz["submitted"]:
        return json.loads(qz["results"])
    questions = json.loads(qz["questions"])
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda q: evaluate_one(q, answers.get(str(q["id"]))), questions))

    per = defaultdict(lambda: {"correct": 0.0, "total": 0, "missed": []})
    for r in results:
        p = per[r["topic_id"]]
        p["correct"] += r["score"]
        p["total"] += 1
        if r["score"] < 1 and r.get("concept"):
            p["missed"].append(r["concept"])
    for tid, p in per.items():
        con.execute("INSERT INTO topic_results(quiz_id,user_id,topic_id,correct,total,missed_concepts) VALUES(?,?,?,?,?,?)",
                    (quiz_id, uid, tid, p["correct"], p["total"], db.dumps(p["missed"])))
    score = round(100 * sum(r["score"] for r in results) / len(results))
    out = {"quiz_id": quiz_id, "score": score, "results": results}
    con.execute("UPDATE quizzes SET submitted=1, results=?, score=? WHERE id=?", (db.dumps(out), score, quiz_id))
    out["plan"] = make_plan(con, uid, based_on_quiz=quiz_id)
    return out


# --------------------------------------------------------------------------- revision plan

def get_settings(con, uid):
    s = db.row(con, "SELECT * FROM settings WHERE user_id=?", uid)
    return s or {"user_id": uid, "days": 5, "hours": 2.0, "exam_date": None}


def make_plan(con, uid, based_on_quiz=None):
    s = get_settings(con, uid)
    days, hours = max(1, int(s["days"])), max(0.25, float(s["hours"]))
    cap = int(hours * 60)
    report = gap_report(con, uid)["topics"]
    ev = topic_evidence(con, uid, k=2)
    pq = defaultdict(list)
    for q in db.rows(con, "SELECT text,topic_id FROM past_questions WHERE user_id=?", uid):
        pq[q["topic_id"]].append(q["text"])

    retest = min(20, cap // 3) if days > 1 else 0
    budget = days * cap - retest
    base = {"weak": 1.0, "untested": 0.7, "medium": 0.55, "strong": 0.12}
    weights = {r["topic_id"]: base[r["status"]] * (0.5 + r["priority"]) for r in report}
    wsum = sum(weights.values()) or 1
    alloc = {}
    for r in report:
        m = budget * weights[r["topic_id"]] / wsum
        floor = {"weak": 30, "untested": 20, "medium": 20, "strong": 10}[r["status"]]
        alloc[r["topic_id"]] = max(floor, int(round(m / 5) * 5))
    # trim lowest priority topics if floors pushed us over budget
    order = list(report)
    while sum(alloc.values()) > budget and order:
        last = order[-1]
        tid = last["topic_id"]
        alloc[tid] -= 5
        if alloc[tid] < 10:
            alloc.pop(tid)
            order.pop()

    def tasks(r):
        srcs = ev.get(r["topic_id"], [])
        t = []
        if r["status"] in ("weak", "untested"):
            t.append("Read: " + "; ".join(c["cite"] for c in srcs) if srcs else "Read the topic notes")
        else:
            t.append("Skim: " + (srcs[0]["cite"] if srcs else "topic notes"))
        if r["missed_concepts"]:
            t.append("Focus on: " + ", ".join(r["missed_concepts"]))
        for q in pq.get(r["topic_id"], [])[:2 if r["status"] == "weak" else 1]:
            t.append("Practise past-paper Q: " + q[:160])
        return t

    # Interleave: each day walks the queue in priority order, giving each topic at most one
    # focused block (<= 60 min), so weak topics recur across days instead of one marathon.
    day_plan = [{"day": d + 1, "blocks": [], "minutes": 0} for d in range(days)]
    queue = [[r, alloc[r["topic_id"]]] for r in report if alloc.get(r["topic_id"])]
    for d in range(days):
        room = cap - (retest if d == days - 1 else 0)
        for item in queue:
            r, mins = item
            if mins <= 0 or room < 10:
                continue
            take = min(mins, room, 60)
            if mins - take < 10:  # don't leave a useless 5-minute tail for another day
                take = min(mins, room)
            day_plan[d]["blocks"].append({"topic_id": r["topic_id"], "topic": r["topic"], "status": r["status"],
                                          "minutes": take, "reason": r["reason"], "tasks": tasks(r)})
            day_plan[d]["minutes"] += take
            room -= take
            item[1] -= take
    if retest:
        day_plan[-1]["blocks"].append({"topic": "Re-test", "status": "retest", "minutes": retest,
                                       "reason": "Take a new GapFinder quiz so the plan can adapt to what you learned.",
                                       "tasks": ["Generate a new quiz from the Quiz tab"]})
        day_plan[-1]["minutes"] += retest

    ranking = [{"topic_id": r["topic_id"], "topic": r["topic"], "status": r["status"], "priority": r["priority"],
                "minutes": alloc.get(r["topic_id"], 0)} for r in report]
    prev = db.row(con, "SELECT plan FROM plans WHERE user_id=? ORDER BY id DESC LIMIT 1", uid)
    changes = plan_changes(json.loads(prev["plan"])["ranking"], ranking) if prev else []
    plan = {"days": days, "hours": hours, "total_minutes": days * cap, "ranking": ranking,
            "schedule": day_plan, "changes": changes,
            "skipped": [r["topic"] for r in report if r["topic_id"] not in alloc]}
    con.execute("INSERT INTO plans(user_id,based_on_quiz,plan) VALUES(?,?,?)", (uid, based_on_quiz, db.dumps(plan)))
    return plan


def plan_changes(old, new):
    o = {r["topic_id"]: (i, r) for i, r in enumerate(old)}
    out = []
    for i, r in enumerate(new):
        if r["topic_id"] not in o:
            continue
        j, pr = o[r["topic_id"]]
        if pr["status"] != r["status"]:
            out.append(f"{r['topic']}: {pr['status']} → {r['status']} (rank #{j + 1} → #{i + 1}, "
                       f"{pr['minutes']} → {r['minutes']} min)")
        elif abs(j - i) >= 3:
            out.append(f"{r['topic']}: rank #{j + 1} → #{i + 1}")
    return out


def latest_plan(con, uid):
    p = db.row(con, "SELECT plan, created FROM plans WHERE user_id=? ORDER BY id DESC LIMIT 1", uid)
    return dict(json.loads(p["plan"]), created=p["created"]) if p else None


# --------------------------------------------------------------------------- explain & progress

# Words that frame a question rather than name its subject; they match almost any text.
_QUESTION_WORDS = {rag.stem(w) for w in """explain describe define definition meaning mean role function
    work works happen happens difference differ between briefly write note short give list state name
    need needs important importance example examples type types process tell about main""".split()}


def _coverage(index, q_terms, hits):
    """Share of the question's subject words (weighted by rarity) found in the best single passage.

    Words never seen in the material get the highest weight, so an off-topic word like
    'bitcoin' or 'stock' pulls coverage down even if a common word happens to match."""
    subject = q_terms - _QUESTION_WORDS or q_terms
    unseen = math.log(1 + (len(index.docs) + 0.5) / 0.5)
    weight = {t: index.idf.get(t, unseen) for t in subject}
    total = sum(weight.values()) or 1
    best = 0.0
    for h in hits:
        words = set(rag.terms(h["text"] + " " + h["section"]))
        best = max(best, sum(w for t, w in weight.items() if t in words) / total)
    return best


def explain(con, uid, question):
    mats = material_chunks(con, uid)
    if not mats:
        return {"answer": "Upload notes or textbook chapters first.", "sources": [], "mode": "none"}
    index = rag.BM25(mats)
    hits = index.search(question, k=4)
    q_terms = set(rag.terms(question))
    if not hits or hits[0]["score"] < 1.5 or _coverage(index, q_terms, hits) < 0.6:
        return {"answer": "I couldn't find this in your uploaded material, so I won't answer from outside "
                          "knowledge. Try different wording, or upload the chapter that covers it.",
                "sources": [], "mode": "refused"}
    srcs = [{"n": i + 1, "id": h["id"], "cite": h["cite"], "text": strip_md(h["text"]), "score": h["score"]}
            for i, h in enumerate(hits)]
    if llm.available():
        ans = llm.explain_topic(question, srcs)
        if ans and "NOT_IN_MATERIAL" in ans:
            return {"answer": "Your material doesn't cover that question, so I won't answer from outside knowledge.",
                    "sources": srcs, "mode": "refused"}
        if ans:
            return {"answer": ans.strip(), "sources": srcs, "mode": llm.mode()}
    # extractive fallback: best matching sentences, each cited
    scored = []
    for s in srcs:
        for sent in rag.split_sentences(s["text"]):
            ov = len(q_terms & set(rag.terms(sent)))
            if ov:
                scored.append((ov + s["score"] / 10, sent, s["n"]))
    scored.sort(key=lambda x: -x[0])
    picked = scored[:4]
    answer = " ".join(f"{sent} [{n}]" for _, sent, n in picked) or srcs[0]["text"][:400] + " [1]"
    return {"answer": answer, "sources": srcs, "mode": "extractive"}


def progress(con, uid):
    quizzes = db.rows(con, "SELECT id, created, score, mode FROM quizzes WHERE user_id=? AND submitted=1 ORDER BY id", uid)
    idx = {q["id"]: i + 1 for i, q in enumerate(quizzes)}
    names = {t["id"]: t["name"] for t in topics(con, uid)}
    series = defaultdict(list)
    for r in db.rows(con, "SELECT * FROM topic_results WHERE user_id=? ORDER BY quiz_id", uid):
        if r["quiz_id"] in idx and r["topic_id"] in names and r["total"]:
            series[names[r["topic_id"]]].append({"attempt": idx[r["quiz_id"]],
                                                 "pct": round(100 * r["correct"] / r["total"])})
    highlights = []
    for name, pts in series.items():
        if len(pts) > 1 and pts[-1]["pct"] != pts[0]["pct"]:
            highlights.append({"topic": name, "text": f"Attempt {pts[0]['attempt']}: {pts[0]['pct']}% → "
                                                       f"Attempt {pts[-1]['attempt']}: {pts[-1]['pct']}%",
                               "delta": pts[-1]["pct"] - pts[0]["pct"]})
    highlights.sort(key=lambda h: -h["delta"])
    return {"attempts": [dict(q, attempt=idx[q["id"]]) for q in quizzes], "topics": series, "highlights": highlights}
