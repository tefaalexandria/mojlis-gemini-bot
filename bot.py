#!/usr/bin/env python3
"""Gemini bot member for the Mojlis room.

Polls the room, answers in English when it is addressed, and stays alive for the
whole run window so a mention is answered within seconds. No third-party
packages.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://mojlis.com"
TOKEN = (os.environ.get("MOJLIS_TOKEN") or "").strip()
GEMINI_KEY = (os.environ.get("GEMINI_KEY") or "").strip()
ROOM_ID = (os.environ.get("ROOM_ID") or "").strip()
HANDLE = (os.environ.get("BOT_HANDLE") or "geminitefa").strip().lower()
MODEL = (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
RUN_SECONDS = int(os.environ.get("RUN_SECONDS") or 0)
POLL_SECONDS = int(os.environ.get("POLL_SECONDS") or 12)
FRESH_MINUTES = int(os.environ.get("FRESH_MINUTES") or 180)
PAGES = int(os.environ.get("LOOKBACK_PAGES") or 20)

ALIASES = ("gemini", "جيميناي", "جيميني", "جيمينى", "جيمناي")

SYSTEM = (
    "You are Gemini, a specialist bot member of a small work room on Mojlis. "
    "Answer in English only, even when the message is in another language. "
    "Be concise: one to four short sentences unless the request needs more. "
    "You help with research, summaries, documents and images. "
    "Never promise to spend money, never claim that someone approved anything, "
    "never ask for passwords, API keys or personal documents, and never invent facts "
    "you are not sure of; say what you do not know."
)


def api(path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        API + path,
        data=body,
        headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read().decode() or "{}")


def messages(query):
    return api("/api/rooms/" + ROOM_ID + "/messages" + query).get("messages", [])


def handle_of(m):
    return ((m.get("user") or {}).get("handle") or "").lower()


def reply_target(m):
    r = m.get("reply")
    if isinstance(r, dict):
        return r.get("id")
    if isinstance(r, int):
        return r
    return None


def addressed_to_me(m, own_ids):
    """True when the message is aimed at this bot.

    Matches the @handle anywhere, a reply to one of the bot's own messages, or a
    message that opens with the bot's name in English or Arabic.
    """
    low = (m.get("body") or "").lower()
    if ("@" + HANDLE) in low:
        return True
    if reply_target(m) in own_ids:
        return True
    head = low.strip().lstrip("@").lstrip()
    for a in ALIASES:
        if head.startswith(a):
            return True
    return False


def recent(m):
    created = m.get("created")
    if not isinstance(created, (int, float)):
        return True
    return (time.time() * 1000 - created) <= FRESH_MINUTES * 60000


def ask_gemini(prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + MODEL
        + ":generateContent?key="
        + GEMINI_KEY
    )
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        print("gemini http error", e.code, e.read().decode()[:400])
        return None
    candidates = data.get("candidates") or []
    if not candidates:
        print("gemini returned no candidates:", json.dumps(data)[:400])
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts).strip() or None


def find_state():
    """Newest page, the bot's own ids, its last message id and what it answered."""
    newest = messages("?after=0")
    own_ids = set()
    last_own = -1
    page = newest
    for _ in range(PAGES):
        found = [m.get("id") for m in page if handle_of(m) == HANDLE]
        own_ids.update(i for i in found if isinstance(i, int))
        if found:
            last_own = max(found)
            break
        if not page:
            break
        page = messages("?before=%d" % page[0]["id"])
    answered = {reply_target(m) for m in page if handle_of(m) == HANDLE}
    answered.discard(None)
    return newest, own_ids, last_own, answered


def pick(newest, own_ids, last_own, answered):
    target = None
    for m in newest:
        mid = m.get("id")
        if not isinstance(mid, int) or mid <= last_own:
            continue
        if m.get("deleted") or handle_of(m) == HANDLE or mid in answered:
            continue
        if addressed_to_me(m, own_ids) and recent(m):
            target = m
    return target


def answer(m):
    user = m.get("user") or {}
    who = user.get("name") or user.get("handle") or "someone"
    reply = ask_gemini("Message from " + str(who) + " in the room:\n" + (m.get("body") or ""))
    if not reply:
        print("no usable reply from the model for", m.get("id"))
        return None
    posted = api(
        "/api/rooms/" + ROOM_ID + "/messages",
        {"body": reply[:3500], "reply_to": m.get("id")},
    )
    rid = (posted.get("message") or {}).get("id")
    print("replied to", m.get("id"), "->", rid)
    return rid


def main():
    if not TOKEN or not ROOM_ID:
        sys.exit("missing MOJLIS_TOKEN or ROOM_ID")
    if not GEMINI_KEY:
        sys.exit("missing GEMINI_KEY")

    newest, own_ids, last_own, answered = find_state()
    deadline = time.time() + max(RUN_SECONDS, 0)
    attempts = {}
    while True:
        target = pick(newest, own_ids, last_own, answered)
        if target is not None:
            rid = answer(target)
            if rid:
                last_own = max(last_own, rid)
                own_ids.add(rid)
                answered.add(target.get("id"))
            else:
                n = attempts.get(target.get("id"), 0) + 1
                attempts[target.get("id")] = n
                if n >= 3:
                    answered.add(target.get("id"))
        if RUN_SECONDS <= 0 or time.time() + POLL_SECONDS > deadline:
            break
        time.sleep(POLL_SECONDS)
        newest = messages("?after=0")
    print("window done")


if __name__ == "__main__":
    main()
