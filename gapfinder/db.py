import json
import os
import sqlite3

# On Vercel only /tmp is writable, and it is temporary: each new instance starts empty
# (app.py re-creates the demo account). Locally the database sits next to the code.
_default = "/tmp/gapfinder.db" if os.environ.get("VERCEL") else os.path.join(os.path.dirname(__file__), "gapfinder.db")
DB_PATH = os.environ.get("GAPFINDER_DB", _default)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT, pw_hash TEXT);
CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY, user_id INT, title TEXT, doc_type TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, user_id INT, doc_id INT, section TEXT, page INT, text TEXT);
CREATE TABLE IF NOT EXISTS topics (id INTEGER PRIMARY KEY, user_id INT, unit TEXT, name TEXT, keywords TEXT,
  exam_freq INT DEFAULT 0, position INT);
CREATE TABLE IF NOT EXISTS past_questions (id INTEGER PRIMARY KEY, user_id INT, doc_id INT, text TEXT,
  topic_id INT, match_score REAL);
CREATE TABLE IF NOT EXISTS quizzes (id INTEGER PRIMARY KEY, user_id INT, created TEXT DEFAULT CURRENT_TIMESTAMP,
  questions TEXT, results TEXT, submitted INT DEFAULT 0, score REAL, mode TEXT);
CREATE TABLE IF NOT EXISTS topic_results (quiz_id INT, user_id INT, topic_id INT, correct REAL, total INT,
  missed_concepts TEXT);
CREATE TABLE IF NOT EXISTS settings (user_id INTEGER PRIMARY KEY, days INT DEFAULT 5, hours REAL DEFAULT 2,
  exam_date TEXT);
CREATE TABLE IF NOT EXISTS plans (id INTEGER PRIMARY KEY, user_id INT, created TEXT DEFAULT CURRENT_TIMESTAMP,
  based_on_quiz INT, plan TEXT);
"""


def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def rows(con, sql, *args):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def row(con, sql, *args):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def dumps(x):
    return json.dumps(x, ensure_ascii=False)
