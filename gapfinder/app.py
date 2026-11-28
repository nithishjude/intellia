"""GapFinder AI - Flask entry point.

Run:  python app.py      then open http://127.0.0.1:5000
Demo: demo@gapfinder.ai / demo123
"""
import os
from functools import wraps


def _load_env_file():
    """Read KEY=value lines from .env beside this file (e.g. HF_TOKEN), without overriding real env vars."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            value = value.strip().strip('"').strip("'")
            if value and not value.startswith("hf_xxxx"):
                os.environ.setdefault(key.strip(), value)


_load_env_file()  # must run before engine/llm read their settings

from flask import Flask, jsonify, redirect, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

import db
import engine
import llm
import rag

HERE = os.path.dirname(os.path.abspath(__file__))
ON_VERCEL = bool(os.environ.get("VERCEL"))
# public/static is served by Vercel's CDN at /static/...; locally Flask serves the same folder.
app = Flask(__name__, static_folder=os.path.join(HERE, "public", "static"), static_url_path="/static")
def _session_secret():
    """Every Vercel instance must sign cookies with the same secret, or a login made on one
    instance is rejected by the next (401 on every request after logging in)."""
    configured = os.environ.get("GAPFINDER_SECRET")
    if configured:
        return configured
    if not ON_VERCEL:
        return "dev-secret-change-me"
    # No secret configured: derive a stable one from the API keys every instance shares.
    import hashlib
    keys = "|".join(os.environ.get(k, "") for k in ("GROQ_API_KEY", "HF_TOKEN", "ANTHROPIC_API_KEY"))
    if keys.strip("|"):
        return hashlib.sha256(("gapfinder-session-v1|" + keys).encode()).hexdigest()
    print("WARNING: set GAPFINDER_SECRET; using a random per-instance session secret")
    return os.urandom(32).hex()


app.secret_key = _session_secret()
# Vercel rejects request bodies over 4.5 MB before they reach Flask
app.config["MAX_CONTENT_LENGTH"] = (4 if ON_VERCEL else 25) * 1024 * 1024

DEMO_EMAIL, DEMO_PASSWORD = "demo@gapfinder.ai", "demo123"
DOC_TYPES = ("syllabus", "notes", "textbook", "past_paper")


def _login(user_id, email):
    session["uid"], session["email"] = user_id, email


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        email = session.get("email")
        if not email:
            return jsonify(error="Please log in"), 401
        # The signed cookie identifies the user by email, never by id: on Vercel every instance has
        # its own temporary database, where the same account can have a different id, and the
        # same id can belong to someone else.
        with db.connect() as con:
            u = db.row(con, "SELECT id FROM users WHERE email=?", email)
        if not u:  # account was created on another instance and doesn't exist here
            session.clear()
            return jsonify(error="Your session expired, please log in again"), 401
        session["uid"] = u["id"]
        return fn(u["id"], *a, **kw)
    return wrapper


def api(fn):
    """Turn ValueErrors into friendly 400s."""
    @wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except ValueError as e:
            return jsonify(error=str(e)), 400
    return wrapper


def seed_material(con, uid):
    sample = os.path.join(HERE, "sample_data")
    for fname, title, dtype in [
        ("cs_syllabus.txt", "cs_syllabus.txt", "syllabus"),
        ("cs_notes_data_structures.txt", "cs_notes_data_structures.txt", "textbook"),
        ("cs_test_paper_1.txt", "cs_test_paper_1.txt", "past_paper"),
        ("cs_test_paper_2.txt", "cs_test_paper_2.txt", "past_paper"),
    ]:
        with open(os.path.join(sample, fname), "rb") as f:
            engine.ingest(con, uid, title, dtype, rag.read_upload(fname, f.read()))


def ensure_demo():
    db.init()
    with db.connect() as con:
        if not db.row(con, "SELECT id FROM users WHERE email=?", DEMO_EMAIL):
            uid = con.execute("INSERT INTO users(email,name,pw_hash) VALUES(?,?,?)",
                              (DEMO_EMAIL, "Demo Student", generate_password_hash(DEMO_PASSWORD))).lastrowid
            seed_material(con, uid)


@app.get("/")
def landing():
    return send_from_directory(app.static_folder, "landing.html")


@app.get("/demo")
def demo_login():
    """One click from the landing page into the demo account (the brief asks for ready demo access)."""
    with db.connect() as con:
        u = db.row(con, "SELECT id FROM users WHERE email=?", DEMO_EMAIL)
    if u:
        _login(u["id"], DEMO_EMAIL)
    view = request.args.get("view", "")
    return redirect("/app" + (f"#{view}" if view.isalnum() else ""))


@app.get("/app")
def index():
    return send_from_directory(app.static_folder, "index.html")


# ---------------------------------------------------------------- auth

@app.post("/api/login")
def login():
    d = request.get_json(force=True)
    with db.connect() as con:
        u = db.row(con, "SELECT * FROM users WHERE email=?", (d.get("email") or "").strip().lower())
    if not u or not check_password_hash(u["pw_hash"], d.get("password") or ""):
        return jsonify(error="Wrong email or password"), 401
    _login(u["id"], u["email"])
    return jsonify(user={"id": u["id"], "name": u["name"], "email": u["email"]})


@app.post("/api/register")
def register():
    d = request.get_json(force=True)
    email = (d.get("email") or "").strip().lower()
    if "@" not in email or len(d.get("password") or "") < 6:
        return jsonify(error="Use a valid email and a password of at least 6 characters"), 400
    with db.connect() as con:
        if db.row(con, "SELECT id FROM users WHERE email=?", email):
            return jsonify(error="That email is already registered"), 400
        uid = con.execute("INSERT INTO users(email,name,pw_hash) VALUES(?,?,?)",
                          (email, d.get("name") or email.split("@")[0], generate_password_hash(d["password"]))).lastrowid
        if d.get("load_sample"):
            seed_material(con, uid)
    _login(uid, email)
    return jsonify(user={"id": uid, "name": d.get("name") or email.split("@")[0], "email": email})


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
@login_required
def me(uid):
    with db.connect() as con:
        u = db.row(con, "SELECT id,name,email FROM users WHERE id=?", uid)
    if not u:
        session.clear()
        return jsonify(error="Please log in"), 401
    return jsonify(user=u, ai=llm.status(), upload_mb=app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024),
                   temporary_storage=ON_VERCEL)


@app.get("/api/ai-status")
@login_required
def ai_status(uid):
    """Polled by the sidebar chip, so running out of credits shows up without a reload."""
    return jsonify(llm.status())


# ---------------------------------------------------------------- materials & topic map

@app.get("/api/documents")
@login_required
def documents(uid):
    with db.connect() as con:
        docs = db.rows(con, """SELECT d.id,d.title,d.doc_type,d.created,
                (SELECT COUNT(*) FROM chunks c WHERE c.doc_id=d.id) AS chunks,
                (SELECT COUNT(*) FROM past_questions p WHERE p.doc_id=d.id) AS questions
                FROM documents d WHERE d.user_id=? ORDER BY d.id""", uid)
    return jsonify(documents=docs)


@app.post("/api/upload")
@login_required
@api
def upload(uid):
    dtype = request.form.get("doc_type", "notes")
    if dtype not in DOC_TYPES:
        raise ValueError("Unknown document type")
    files = request.files.getlist("files")
    pasted = (request.form.get("text") or "").strip()
    added = []
    with db.connect() as con:
        for f in files:
            pages = rag.read_upload(f.filename, f.read())
            if not any(t.strip() for _, t in pages):
                raise ValueError(f"No text found in {f.filename} (scanned PDFs need OCR first)")
            added.append(engine.ingest(con, uid, f.filename, dtype, pages))
        if pasted:
            title = request.form.get("title") or f"Pasted {dtype.replace('_', ' ')}"
            added.append(engine.ingest(con, uid, title, dtype, [(None, pasted)]))
    if not added:
        raise ValueError("Choose a file or paste some text")
    return jsonify(added=added)


@app.delete("/api/documents/<int:doc_id>")
@login_required
def delete_doc(uid, doc_id):
    with db.connect() as con:
        d = db.row(con, "SELECT * FROM documents WHERE id=? AND user_id=?", doc_id, uid)
        if not d:
            return jsonify(error="Not found"), 404
        con.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        con.execute("DELETE FROM past_questions WHERE doc_id=?", (doc_id,))
        con.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        engine.map_past_questions(con, uid)
    return jsonify(ok=True)


@app.post("/api/topic-map/from-notes")
@login_required
@api
def topic_map_from_notes(uid):
    doc_ids = (request.get_json(silent=True) or {}).get("doc_ids") or None
    with db.connect() as con:
        n = engine.topics_from_notes(con, uid, doc_ids)
    return jsonify(topics=n)


@app.get("/api/topic-map")
@login_required
def topic_map(uid):
    with db.connect() as con:
        return jsonify(engine.topic_map(con, uid))


# ---------------------------------------------------------------- quiz loop

@app.post("/api/quiz")
@login_required
@api
def new_quiz(uid):
    n = int((request.get_json(silent=True) or {}).get("max_questions", 15))
    with db.connect() as con:
        return jsonify(engine.create_quiz(con, uid, max_q=max(3, min(n, 20))))


@app.post("/api/quiz/<int:quiz_id>/submit")
@login_required
@api
def submit(uid, quiz_id):
    answers = (request.get_json(force=True) or {}).get("answers", {})
    with db.connect() as con:
        return jsonify(engine.submit_quiz(con, uid, quiz_id, answers))


@app.get("/api/quizzes")
@login_required
def quizzes(uid):
    with db.connect() as con:
        return jsonify(quizzes=db.rows(con, "SELECT id,created,score,mode,submitted FROM quizzes WHERE user_id=? ORDER BY id DESC", uid))


@app.get("/api/quiz/<int:quiz_id>/results")
@login_required
def quiz_results(uid, quiz_id):
    import json
    with db.connect() as con:
        q = db.row(con, "SELECT results FROM quizzes WHERE id=? AND user_id=? AND submitted=1", quiz_id, uid)
    return (jsonify(json.loads(q["results"])) if q else (jsonify(error="Not found"), 404))


@app.get("/api/gap-report")
@login_required
def gaps(uid):
    with db.connect() as con:
        return jsonify(engine.gap_report(con, uid))


@app.get("/api/plan")
@login_required
def plan(uid):
    with db.connect() as con:
        p = engine.latest_plan(con, uid) or engine.make_plan(con, uid)
        return jsonify(plan=p, settings=engine.get_settings(con, uid))


@app.post("/api/plan")
@login_required
@api
def replan(uid):
    d = request.get_json(force=True)
    days, hours = int(d.get("days", 5)), float(d.get("hours", 2))
    if not (1 <= days <= 60 and 0.25 <= hours <= 12):
        raise ValueError("Days must be 1-60 and hours per day 0.25-12")
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO settings(user_id,days,hours) VALUES(?,?,?)", (uid, days, hours))
        return jsonify(plan=engine.make_plan(con, uid), settings=engine.get_settings(con, uid))


@app.post("/api/explain")
@login_required
@api
def explain(uid):
    q = ((request.get_json(force=True) or {}).get("question") or "").strip()
    if not q:
        raise ValueError("Ask a question")
    with db.connect() as con:
        return jsonify(engine.explain(con, uid, q))


@app.get("/api/progress")
@login_required
def progress(uid):
    with db.connect() as con:
        return jsonify(engine.progress(con, uid))


if ON_VERCEL:
    # serverless: there is no __main__; each new instance starts with an empty /tmp database,
    # so create the tables and the demo account as soon as the module loads
    ensure_demo()

if __name__ == "__main__":
    ensure_demo()
    llm.probe()  # find out now whether the AI really answers (token valid, credits left)
    s = llm.status()
    print(f"GapFinder AI on http://127.0.0.1:5000  (AI mode: "
          f"{s['mode'] + ' ' + s['model'] if s['model'] else 'offline - ' + (s['reason'] or 'unknown')})")
    print(f"Demo login: {DEMO_EMAIL} / {DEMO_PASSWORD}")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
