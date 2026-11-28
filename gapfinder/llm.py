"""Generation layer: the only module that talks to a language model.

Every function here receives *already retrieved* passages and is instructed to
use only those passages. If no API credentials are available (or a call fails),
callers fall back to deterministic offline generators in engine.py, so the app
always works for a demo.
"""
import json
import os
import re
import time

import urllib.error
import urllib.request

def _placeholder(v):
    return not v or v.startswith(("hf_xxxx", "gsk_xxxx"))


# OpenAI-compatible chat providers. Models are tried in order; the first that answers is kept.
OPENAI_COMPATIBLE = {
    # Free tier with no card: limits are per model per day. Each model has its own quota, so when one
    # runs out the next is tried. (Llama 3.x was retired from Groq in 2026.)
    "groq": {
        "name": "Groq", "key": os.environ.get("GROQ_API_KEY"),
        "url": os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1") + "/chat/completions",
        "models": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
    },
    # Needs purchased credits or PRO since free monthly credits ended.
    "huggingface": {
        "name": "Hugging Face", "key": os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACEHUB_API_TOKEN"),
        "url": os.environ.get("HF_BASE_URL", "https://router.huggingface.co/v1") + "/chat/completions",
        "models": ["meta-llama/Llama-3.1-8B-Instruct", "Qwen/Qwen2.5-72B-Instruct", "Qwen/Qwen2.5-7B-Instruct"],
    },
}
for _p in OPENAI_COMPATIBLE.values():
    if _placeholder(_p["key"]):
        _p["key"] = None


def _pick_provider():
    forced = os.environ.get("GAPFINDER_PROVIDER", "").lower()
    if os.environ.get("GAPFINDER_OFFLINE") == "1" or forced == "offline":
        return "offline"
    if forced in ("claude", *OPENAI_COMPATIBLE):
        return forced
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
        return "claude"
    for name, p in OPENAI_COMPATIBLE.items():  # Groq first: it has a free tier
        if p["key"]:
            return name
    return "offline"


PROVIDER = _pick_provider()
_OAI = OPENAI_COMPATIBLE.get(PROVIDER)
MODEL = os.environ.get("GAPFINDER_MODEL") or ("claude-opus-5-5" if PROVIDER == "claude" else _OAI["models"][0] if _OAI else None)
_PREFERRED = MODEL
_client = None
_disabled = PROVIDER == "offline"
last_error = None
# Why the AI is currently off, in words a student understands (None while it works).
offline_reason = None if PROVIDER != "offline" else "no API key"
_paused_until = 0.0  # out of credits / rate limited: skip calls until this time, then try again
_bad_models = set()  # models this account can't use, so we stop asking for them

OUT_OF_CREDITS_RETRY = 600  # seconds; new credits are picked up without a restart
RATE_LIMIT_RETRY = 60


def _pause(reason, seconds):
    global offline_reason, _paused_until
    offline_reason = reason
    _paused_until = time.time() + seconds


def mode():
    return PROVIDER if available() else "offline"


def status():
    """What the UI shows: the provider in use, or offline with the reason."""
    on = available()
    return {"mode": PROVIDER if on else "offline", "model": MODEL if on else None,
            "provider": PROVIDER, "reason": None if on else offline_reason, "error": last_error}


def available():
    global _client, _disabled, offline_reason
    if _disabled:
        return False
    if _paused_until:
        if time.time() < _paused_until:
            return False
        offline_reason = None  # pause over: the next call tries the model again
    if PROVIDER == "claude" and _client is None:
        try:
            import anthropic

            _client = anthropic.Anthropic()
        except Exception:
            _disable("Claude SDK not installed")
            return False
    return True


def _oai_request(model, system, user, max_tokens):
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": min(max_tokens, 4096),
        "temperature": 0.3,
    }
    if "gpt-oss" in model:
        # reasoning models spend output tokens thinking; at the default level a 15-question quiz
        # runs out of tokens before the JSON is finished. The answers are grounded, so low is enough.
        payload["reasoning_effort"] = "low"
    body = json.dumps(payload).encode()
    req = urllib.request.Request(_OAI["url"], data=body, method="POST", headers={
        "Authorization": f"Bearer {_OAI['key']}", "Content-Type": "application/json",
        "User-Agent": "GapFinder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"].get("content") or ""


_MODEL_UNUSABLE = re.compile(r"not supported|does not exist|not found|decommissioned|not a chat model|model_not_found", re.I)


def _call_oai(system, user, max_tokens):
    """OpenAI-compatible chat completions (Groq, Hugging Face), with model fallback."""
    global last_error, MODEL
    name = _OAI["name"]
    # always start from the preferred model: a fallback after a per-minute limit shouldn't stick
    candidates = [m for m in dict.fromkeys([_PREFERRED] + _OAI["models"]) if m not in _bad_models]
    for model in candidates:
        try:
            out = _oai_request(model, system, user, max_tokens)
            MODEL = model
            last_error = None  # working again: don't show an old failure in the status
            return out
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            last_error = f"{PROVIDER} {e.code} ({model}): {detail}"
            if e.code == 401:
                _disable(f"{name} key rejected")  # every model will fail the same way
                return None
            if e.code == 402:
                _pause(f"out of {name} credits", OUT_OF_CREDITS_RETRY)
                return None
            if e.code in (404,) or (e.code in (400, 422) and _MODEL_UNUSABLE.search(detail)):
                _bad_models.add(model)  # not available to this account: don't ask again
                continue
            if e.code in (413, 429):
                continue  # this model's free limit is used up (tokens or requests): try the next model
            return None  # other errors (bad request, server error): offline for this call only
        except Exception as e:
            last_error = f"{PROVIDER} ({model}): {e!r}"
            _pause(f"can't reach {name}", RATE_LIMIT_RETRY)
            return None
    if candidates and all(m in _bad_models for m in candidates):
        _disable(f"no supported {name} model for this account")
    elif last_error and (" 429 " in last_error or " 413 " in last_error):
        _pause(f"{name} free limit reached, retrying shortly", RATE_LIMIT_RETRY)
    return None


def probe():
    """One tiny call at startup so the status is right before anyone uses the AI.
    A request refused for missing credits costs nothing."""
    if available():
        _call("Reply with OK.", "OK", max_tokens=5)


def _call(system, user, max_tokens=8000, effort="low"):
    """Single model call. Returns text or None on any failure (callers then fall back offline)."""
    global last_error
    if not available():
        return None
    if _OAI:
        return _call_oai(system, user, max_tokens)
    try:
        import anthropic

        resp = _client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            extra_body={"fallbacks": "default"},
        )
        if resp.stop_reason == "refusal":
            last_error = "model declined the request"
            return None
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    except anthropic.AuthenticationError as e:
        last_error = f"auth: {e}"
        _disable("Claude API key rejected")
    except anthropic.RateLimitError as e:
        last_error = f"rate limited: {e}"
        _pause("rate limited", RATE_LIMIT_RETRY)
    except anthropic.APIStatusError as e:
        last_error = f"api {e.status_code}: {e}"
        if e.status_code == 402 or "credit balance" in str(e).lower():
            _pause("out of Claude API credits", OUT_OF_CREDITS_RETRY)
    except anthropic.APIConnectionError as e:
        last_error = f"connection: {e}"
        _pause("can't reach the Claude API", RATE_LIMIT_RETRY)
    except Exception as e:  # never let generation crash the app
        last_error = repr(e)
    return None


def _disable(reason):
    global _disabled, offline_reason
    _disabled = True
    offline_reason = reason


def _json(text):
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except json.JSONDecodeError:
        end = max(text.rfind("}"), text.rfind("]"))
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            return None


def passages_block(chunks):
    return "\n\n".join(f"<passage id=\"{c['id']}\" source=\"{c['cite']}\">\n{c['text']}\n</passage>" for c in chunks)


GROUNDING_RULES = (
    "You are part of GapFinder, a study-diagnosis app. You must use ONLY the passages supplied by the "
    "retrieval system. Do not use outside knowledge, even when you know the subject well. If the passages "
    "do not contain what is needed, say so instead of filling the gap."
)


def parse_syllabus(syllabus_text):
    sys = GROUNDING_RULES + " Your job now is to turn a syllabus into a topic map."
    user = (
        "Convert this syllabus into JSON: {\"units\":[{\"unit\":str,\"topics\":[{\"name\":str,"
        "\"keywords\":[str,...]}]}]}. Keep the syllabus's own wording for names; keywords are 3-8 terms "
        "taken from the syllabus line (and its sub-points) that help match questions to the topic. "
        "Return JSON only.\n\n<syllabus>\n" + syllabus_text[:20000] + "\n</syllabus>"
    )
    return _json(_call(sys, user, max_tokens=6000))


def generate_questions(topic_specs, n_short=1):
    """topic_specs: list of {topic_id, topic, chunks:[{id,cite,text}], count}."""
    sys = GROUNDING_RULES + " Your job now is to write diagnostic quiz questions."
    blocks = []
    for t in topic_specs:
        blocks.append(
            f"<topic id=\"{t['topic_id']}\" name=\"{t['topic']}\" questions=\"{t['count']}\">\n"
            + passages_block(t["chunks"]) + "\n</topic>"
        )
    user = (
        "Write diagnostic questions for each topic below, exactly the number requested per topic. "
        "Each question must be answerable from ONE passage of that topic, and must cite that passage id. "
        "Test understanding (why/how/which-is-true), not trivia about wording. "
        f"Make exactly {n_short} of all questions type \"short\" (a 1-2 sentence answer); the rest are \"mcq\" "
        "with 4 options, one correct, distractors plausible but clearly wrong according to the passage. "
        "Also tag each question with the concept (sub-idea) it checks, in 2-5 words.\n\n"
        "Return JSON only: {\"questions\":[{\"topic_id\":int,\"type\":\"mcq\"|\"short\",\"question\":str,"
        "\"options\":[str,str,str,str] (mcq only),\"answer\":str (the exact correct option text, or a model "
        "answer for short),\"concept\":str,\"passage_id\":int,\"evidence\":str (the exact sentence from the "
        "passage that supports the answer)}]}\n\n" + "\n\n".join(blocks)
    )
    data = _json(_call(sys, user, max_tokens=12000))
    if isinstance(data, dict):
        return data.get("questions")
    return data if isinstance(data, list) else None


def explain_mcq(question, chosen, correct, passage):
    sys = GROUNDING_RULES + " Your job now is to give feedback on a quiz answer."
    user = (
        f"Question: {question}\nStudent chose: {chosen}\nCorrect answer: {correct}\n\n"
        + passages_block([passage])
        + "\n\nIn 2-3 sentences, tell the student why the correct answer is right"
        + (" and why their choice is wrong" if chosen != correct else "")
        + ", quoting or paraphrasing the passage. Plain text, no preamble."
    )
    return (_call(sys, user, max_tokens=1500) or "").strip() or None


def grade_short(question, model_answer, student_answer, passage):
    sys = GROUNDING_RULES + " Your job now is to grade a short answer strictly against the passage."
    user = (
        f"Question: {question}\nReference answer: {model_answer}\nStudent answer: {student_answer or '(blank)'}\n\n"
        + passages_block([passage])
        + "\n\nGrade the student's answer against the passage. Return JSON only: "
        "{\"score\": 0 | 0.5 | 1, \"feedback\": str (2-3 sentences: what was right, what was missing or wrong, "
        "based on the passage)}"
    )
    return _json(_call(sys, user, max_tokens=1500))


def explain_topic(question, chunks):
    sys = GROUNDING_RULES + (
        " Your job now is to explain a topic to a student. Cite passages inline as [1], [2] matching the "
        "numbered passages. Every factual sentence needs a citation. If the passages do not cover the "
        "question, reply exactly: NOT_IN_MATERIAL"
    )
    numbered = "\n\n".join(f"[{i + 1}] ({c['cite']})\n{c['text']}" for i, c in enumerate(chunks))
    user = f"<passages>\n{numbered}\n</passages>\n\nStudent's question: {question}\n\nAnswer clearly in under 200 words."
    return _call(sys, user, max_tokens=4000)
