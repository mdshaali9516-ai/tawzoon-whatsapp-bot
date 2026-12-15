# ============================================================
#  TawZoon WhatsApp Bot (NEW, 14 Dec 2026)
#  Separate from Messenger bot — that one is untouched.
#  Number: +880 1337-176925 (coexistence: app + Cloud API)
#
#  SECRETS (env only, Sha Ali pastes himself):
#    VERIFY_TOKEN, WHATSAPP_TOKEN, APP_SECRET (optional)
#    PHONE_NUMBER_ID (default below), AI keys: see ai.py
# ============================================================
import hashlib
import hmac
import os
import re
import sys
import threading
import time
from collections import deque

import requests
from dotenv import load_dotenv
from flask import Flask, request

from ai import get_ai_reply, extract_screenshot_product_info, transcribe_audio
from product_search import (EXACT_NOT_FOUND_REPLY,
                            FALLBACK_REPLY as PRODUCT_FALLBACK,
                            INVALID_SKU_REPLY, extract_sku, normalize,
                            format_product_reply, is_likely_product_query,
                            search_live_product, search_live_product_result,
                            visual_search_live, fetch_catalog)
from faq import detect_intent, intent_reply, faq_reply, LINKS_BLOCK

load_dotenv()

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
APP_SECRET = os.getenv("APP_SECRET", "")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "939894912539389")
PORT = int(os.getenv("PORT", "5000"))
GRAPH = "https://graph.facebook.com/v21.0"

SEEN_MESSAGE_IDS = deque(maxlen=500)
HUMAN_PAUSED = {}  # wa_id -> expiry (owner manual reply / handoff)
LINKS_SENT = set()
# Last product picture per sender, so a follow-up text like
# "ata ase" / "eta ache?" still searches that picture.
RECENT_IMAGES = {}  # wa_id -> {bytes, mime, media_id, caption, at}
RECENT_IMAGE_TTL = 600
FOLLOWUP_WAIT_SECONDS = 40  # caption text may precede image >8s live  # 10 minutes
# Duplicate triggers (same picture bytes / same text re-delivered
# or re-sent moments later) must not get a second identical reply.
RECENT_TRIGGERS = {}  # (wa_id, kind, digest) -> expiry
IMAGE_DEDUPE_TTL = 120
TEXT_DEDUPE_TTL = 30
# One product reply per sender per short window, whatever the
# source: picture event + follow-up "ata ase" must not send the
# identical product reply twice.
RECENT_PRODUCT_REPLIES = {}  # wa_id -> (key, expiry)
PRODUCT_REPLY_DEDUPE_TTL = 120
_SENDER_LOCKS = {}
_SENDER_LOCKS_GUARD = threading.Lock()

app = Flask(__name__)


def already_seen(mid):
    if not mid:
        return False
    if mid in SEEN_MESSAGE_IDS:
        return True
    SEEN_MESSAGE_IDS.append(mid)
    return False


@app.route("/", methods=["GET"])
def home():
    return "TawZoon WhatsApp Bot is running!", 200


@app.route("/webhook", methods=["GET"])
def verify_webhook():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")
    if mode == "subscribe" and VERIFY_TOKEN and token == VERIFY_TOKEN:
        print("Webhook verified by Meta.")
        return challenge, 200
    return "Verification token mismatch", 403


def signature_is_valid(payload):
    if not APP_SECRET:
        return True
    header = request.headers.get("X-Hub-Signature-256", "")
    if not header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


@app.route("/webhook", methods=["POST"])
def receive_webhook():
    payload = request.get_data()
    if not signature_is_valid(payload):
        return "Invalid signature", 403
    data = request.get_json(silent=True) or {}
    if data.get("object") != "whatsapp_business_account":
        return "OK", 200
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            handle_change(change)
    return "OK", 200


def handle_change(change):
    field = change.get("field")
    print(f"Webhook field={field} keys={list((change.get('value') or {}).keys())}", flush=True)
    value = change.get("value") or {}
    # Owner replied manually in WhatsApp Business app -> pause 1 min
    if field in ("smb_message_echoes", "message_echoes"):
        echoes = value.get("message_echoes") or value.get("messages") or []
        for echo in echoes:
            if already_seen(echo.get("id")):
                continue
            rid = echo.get("to") or echo.get("recipient_id")
            if rid:
                HUMAN_PAUSED[str(rid)] = time.time() + 60
                _remember(str(rid),"business",extract_text(echo) or "[product photo]")
                if echo.get("type")=="image":
                    RECENT_IMAGES[str(rid)]={"bytes":None,"mime":None,
                        "media_id":(echo.get("image") or {}).get("id"),
                        "caption":extract_text(echo),"at":time.time(),
                        "answered_at":0,"owner_sent":True}
                print("Owner took over chat — bot paused 1 min there.")
        return
    if field != "messages":
        return  # statuses, history sync, app state: ignore
    names = {}
    for contact in value.get("contacts") or []:
        names[str(contact.get("wa_id"))] = (contact.get("profile") or {}).get("name", "")
    for message in value.get("messages") or []:
        handle_message(message, names.get(str(message.get("from")), ""), (value.get("contacts") or [{}])[0].get("wa_id"))


def extract_text(message):
    t = message.get("type")
    if t == "text":
        return (message.get("text") or {}).get("body", "").strip()
    if t in ("image", "video", "document"):
        return ((message.get(t) or {}).get("caption") or "").strip()
    if t == "button":
        return (message.get("button") or {}).get("text", "").strip()
    if t == "interactive":
        inter = message.get("interactive") or {}
        for key in ("button_reply", "list_reply"):
            if inter.get(key):
                return (inter[key].get("title") or "").strip()
    if t == "reaction":
        return "👍"
    return ""


def fetch_image_bytes(media_id):
    """WhatsApp media needs auth: id -> url -> bytes."""
    if not media_id or not WHATSAPP_TOKEN:
        return None, None
    try:
        r = requests.get(f"{GRAPH}/{media_id}",
                         headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"}, timeout=10)
        if r.status_code != 200:
            return None, None
        url = r.json().get("url")
        img = requests.get(url, headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}"}, timeout=15)
        if img.status_code == 200 and img.content:
            return img.content, img.headers.get("Content-Type", "image/jpeg").split(";")[0]
    except requests.RequestException:
        pass
    return None, None


_IMAGE_FOLLOWUP = re.compile(
    r"^\s*(ata|eta|eita|oita|oi\s*ta|product\s*ta|এটা|এইটা|ওইটা|ওটা|প্রোডাক্টটা)?\s*"
    r"(ase|ache|ace|available|আছে|আসে)?\s*"
    r"(nibo|kinbo|kinte\s*chai|nite\s*chai|dam|price|link|নিবো|কিনবো|দাম|লিংক)?\s*[?.!]*\s*$",
    re.IGNORECASE)


def is_image_followup(text):
    """Short follow-up referring to the picture just sent:
    'ata ase', 'eta ache?', 'এটা আছে', 'eta nibo', 'dam koto'."""
    t = (text or "").strip().lower()
    if not t or len(t) > 40:
        return False
    if "dam koto" in t or "দাম কত" in t:
        # "hoodie kinte chai dam koto" names the product — that
        # is a category price ask, not a picture follow-up.
        if any(w in t for w in ("hoodie","হুডি","jacket","জ্যাকেট",
                "shirt","শার্ট","pant","প্যান্ট","panjabi","পাঞ্জাবি",
                "shoes","জুতা","saree","শাড়ি","watch","ঘড়ি",
                "bag","ব্যাগ","product","প্রোডাক্ট")):
            return False
        return True
    if any(w in t for w in ("এটা কি নাই","এটা আছে নি","আছে নি","কি নাই","ache ni","ase ni","ki nai","বলছি এ","eta ki nai")):
        return True
    m = _IMAGE_FOLLOWUP.match(t)
    # Must contain a demonstrative or an availability word —
    # a bare "nibo"/"link" alone is not a picture follow-up.
    return bool(m and (m.group(1) or m.group(2)))


_AVAIL_WORDS=("ache ni","ase ni","ache ki","ase ki","ki nai","ache?","ase?","available","stock ache","stock ase","আছে নি","আসে নি","কি নাই","আছে কি","স্টক আছে","পাওয়া যাবে","pawa jabe")
def is_availability_question(text):
    t=(text or "").strip().lower()
    return bool(t) and (is_image_followup(t) or any(w in t for w in _AVAIL_WORDS))
def is_explicit_availability(text):
    t=(text or "").lower()
    return any(w in t for w in ("আছে নি","আসে নি","কি নাই","ache ni","ase ni","ki nai","বলছি এ"))
RECENT_AVAILABILITY={}
_AVAIL_CLAIM_LOCK=threading.Lock()
def _availability_duplicate(sender):
    # Atomic claim: live double reply 15 Dec ("product ta ache?"
    # got generic ack + correct ask). Claim BEFORE the followup
    # wait/sender lock so a concurrent duplicate webhook/retry
    # pair can only ever produce ONE reply.
    now=time.time()
    with _AVAIL_CLAIM_LOCK:
        if now-RECENT_AVAILABILITY.get(sender,0)<=45:
            return True
        RECENT_AVAILABILITY[sender]=now
        return False

RECENT_CONTEXT={}  # sender -> [(role,text,at)] last turns, 2h
# In-process "brain" summary per sender: topic / correction /
# last ask survive turn-trimming (a restart still loses it —
# no DB; the summary at least keeps the thread's point while
# the process lives, instead of only raw last lines).
TOPIC_MEMORY={}  # sender -> {topic, correction, last_ask, at}
_TOPIC_WORDS=(("product","প্রোডাক্ট","hoodie","হুডি","dam","দাম","price","ছবি","photo","sku"),
 ("order","অর্ডার","delivery","ডেলিভারি","ferot","ফেরত"),
 ("office","অফিস"),("balance","ব্যালেন্স","withdraw","টাকা","commission","কমিশন"),
 ("account","অ্যাকাউন্ট","register","login","download","অ্যাপ"),
 ("kaj","কাজ","resell","রিসেল","income","ইনকাম","team","টিম","reference","রেফারেন্স"))
_TOPIC_NAMES=("product/price","order/delivery","office","money/balance",
              "account/app","work/reselling")
def _remember(sender,role,text):
    if not sender or not str(text or "").strip(): return
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=7200]
    turns.append((role,str(text).strip()[:300],time.time()))
    RECENT_CONTEXT[sender]=turns[-20:]
    if role=="customer":
        low=str(text).lower()
        mem=TOPIC_MEMORY.get(sender) or {}
        for words,name in zip(_TOPIC_WORDS,_TOPIC_NAMES):
            if any(w in low for w in words):
                mem["topic"]=name; break
        if _is_correction(text):
            mem["correction"]=str(text).strip()[:200]
        mem["last_ask"]=str(text).strip()[:200]
        mem["at"]=time.time()
        TOPIC_MEMORY[sender]=mem
def _context_text(sender):
    turns=[t for t in RECENT_CONTEXT.get(sender,[]) if time.time()-t[2]<=7200]
    lines=[]
    mem=TOPIC_MEMORY.get(sender) or {}
    if mem and time.time()-mem.get("at",0)<=7200:
        bits=[f"topic={mem['topic']}"] if mem.get("topic") else []
        if mem.get("correction"):
            bits.append(f"customer corrected us: {mem['correction']}")
        if bits:
            lines.append("memory summary (remember this, do not "
                         "re-ask it): " + "; ".join(bits))
    lines+=[f"{r}: {t}" for r,t,_ in turns[-12:]]
    img=RECENT_IMAGES.get(sender) or {}
    if img and time.time()-img.get("at",0)<=RECENT_IMAGE_TTL:
        lines.append("context: customer/business recently shared a product photo"
                     +(" (quoted/referenced)" if img.get("owner_sent") else "")
                     +(f" caption={img.get('caption')}" if img.get("caption") else ""))
    return "\n".join(lines)

def _is_duplicate_trigger(sender, kind, digest, ttl):
    now = time.time()
    for key in [k for k, exp in RECENT_TRIGGERS.items() if exp <= now]:
        del RECENT_TRIGGERS[key]
    key = (sender, kind, digest)
    if RECENT_TRIGGERS.get(key, 0) > now:
        return True
    RECENT_TRIGGERS[key] = now + ttl
    return False


def _sender_lock(sender):
    with _SENDER_LOCKS_GUARD:
        return _SENDER_LOCKS.setdefault(sender, threading.Lock())


def handle_message(message, profile_name="", contact_wa_id=None):
    sender = str(message.get("from") or contact_wa_id or "")
    # Caption race: register a pending image before the sender
    # lock; a separate "ata ase" text arriving first waits briefly
    # for the picture instead of getting a generic reply plus a
    # second picture reply (Messenger live double-reply, 15 Dec).
    if message.get("type") == "image":
        _old=RECENT_IMAGES.get(sender) or {}
        RECENT_IMAGES[sender] = {
            "bytes": None, "mime": None,
            "media_id": (message.get("image") or {}).get("id"),
            "caption": extract_text(message), "at": time.time(),
            "answered_at": _old.get("answered_at",0) if _old.get("claimed_by_followup") else 0,
            "claimed_by_followup": bool(_old.get("claimed_by_followup")),
            "pending": True}
    elif is_image_followup(extract_text(message)):
        if _availability_duplicate(sender):
            print("Availability already claimed — one reply only.",
                  flush=True)
            return
        _start = time.time()
        _prev = RECENT_IMAGES.get(sender) or {}
        # No picture ever/pending: caption race only needs a
        # brief wait; 40s idle made replies late + race-prone.
        _wait = FOLLOWUP_WAIT_SECONDS if _prev else min(
            FOLLOWUP_WAIT_SECONDS, 4)
        if _prev.get('answered_at') and _start - _prev['answered_at'] <= 180:
            _wait = min(_wait, 20)
        while time.time() - _start < _wait:
            _r = RECENT_IMAGES.get(sender)
            if _r and _r.get("at", 0) >= _start - 2:
                break
            if _r and _r.get("answered_at", 0) >= _start:
                break
            if _r and not _r.get("answered_at") \
                    and time.time() - _r.get("at", 0) <= RECENT_IMAGE_TTL:
                break
            time.sleep(0.25)
    with _sender_lock(sender):
        _handle_message_locked(message, profile_name, contact_wa_id)


def _handle_message_locked(message, profile_name="", contact_wa_id=None):
    print(f"Handle message type={message.get('type')}", flush=True)
    sender = str(message.get("from") or contact_wa_id or "")
    if not sender or already_seen(message.get("id")):
        print("Duplicate/no sender — skip.", flush=True)
        return
    if HUMAN_PAUSED.get(sender, 0) > time.time():
        print("Owner/human chat — bot silent.", flush=True)
        return
    text = extract_text(message)
    is_image = message.get("type") == "image"
    if message.get("type")=="audio":
        _aud=message.get("audio") or {}
        _ab,_am=fetch_image_bytes(_aud.get("id"))
        text=transcribe_audio(_ab,_am or _aud.get("mime_type"))
        print(f"Voice transcript: {text[:120]!r}",flush=True)
        if not text:
            mark_read_typing(message.get("id"))
            _vf=_voice_fail_reply(sender)
            if _vf: send_message(sender,add_respect(_vf,profile_name,sender=sender,context=_context_text(sender),customer_text=text))
            return
        _voice_fail_reset(sender)
        if is_image_followup(text) and _availability_duplicate(sender):
            print("Voice availability already claimed — one reply.",
                  flush=True)
            return
    image_bytes = image_mime = None
    if is_image:
        media_id = (message.get("image") or {}).get("id")
        _pend = RECENT_IMAGES.get(sender) or {}
        if _pend.get("media_id") == media_id \
                and _pend.get("claimed_by_followup") \
                and time.time() - _pend.get("answered_at", 0) <= 180:
            print("Follow-up already answered this picture.", flush=True)
            return
        image_bytes, image_mime = fetch_image_bytes(media_id)
        # Remember it: the customer often sends the picture first
        # and only then asks "ata ase" in a separate message.
        # A NEW screenshot always gets a reply, even if the same
        # product/bytes were answered before (webhook retries are
        # already stopped by message-id). Dedupe only stops the
        # picture + "ata ase" double reply, via answered_at below.
        RECENT_IMAGES[sender] = {
            "bytes": image_bytes, "mime": image_mime,
            "media_id": media_id, "caption": text, "at": time.time(),
            "answered_at": 0}
    elif is_image_followup(text):
        recent = RECENT_IMAGES.get(sender)
        _quoted=bool((message.get("context") or {}).get("id"))
        if recent and time.time() - recent.get("answered_at", 0) <= 180 \
                and not _quoted and not is_explicit_availability(text):
            print("Picture already answered — no double reply.", flush=True)
            return
        # Availability claim already taken at entry (atomic).
        if recent and time.time() - recent["at"] <= RECENT_IMAGE_TTL:
            recent["claimed_by_followup"] = True
            is_image = True
            image_bytes, image_mime = recent["bytes"], recent["mime"]
            if not image_bytes and recent.get("media_id"):
                image_bytes, image_mime = fetch_image_bytes(recent["media_id"])
                recent["bytes"], recent["mime"] = image_bytes, image_mime
            print("Follow-up text — searching last picture.", flush=True)
    if message.get("type") == "text" and text:
        digest = hashlib.sha256(
            re.sub(r"\s+", " ", text.strip().lower()).encode()).hexdigest()
        if _is_duplicate_trigger(sender, "text", digest, TEXT_DEDUPE_TTL):
            print("Duplicate message — no second identical reply.", flush=True)
            return
    if not text and not is_image:
        mark_read_typing(message.get("id"))
        send_message(sender, add_respect(
            "আপনার মেসেজটি পেয়েছি। আপনি কি জানতে চাচ্ছেন একটু লিখে পাঠাবেন? "
            "তাহলে বুঝিয়ে দিতে পারব।", profile_name, sender=sender,
            context=_context_text(sender), customer_text=text))
        return

    mark_read_typing(message.get("id"))
    if is_image_followup(text) and not is_image:
        send_message(sender, add_respect(
            _unidentified_product_ask("ache"), profile_name,
            sender=sender, context=_context_text(sender),
            customer_text=text))
        return
    print("Building reply...", flush=True)
    _ctx = _context_text(sender)
    _remember(sender,"customer",text or "[product photo]")
    reply = build_reply(text, has_image=is_image, image_bytes=image_bytes,
                        image_mime=image_mime, context=_ctx)
    intent = detect_intent(text, has_image=is_image)
    if intent in ("product_buy", "screenshot") and "" not in reply:
        reply = reply.rstrip()
    if intent in ("kaj_reseller", "moderator", "salary", "money",
                  "team", "reference", "products_work") \
            and not is_availability_question(text) \
            and not _no_pitch(text):
        if LINKS_BLOCK not in reply:
            reply = re.sub(r"https?://\S+", "", reply)
            reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S).strip() + "\n\n" + LINKS_BLOCK
        LINKS_SENT.add(sender)
    # Section/product/profile replies keep only their own correct
    # link — never append work links to them.
    if "tawzoon.ai.studio/download" in reply:
        LINKS_SENT.add(sender)

    reply = _apply_overrides(text, reply, _ctx)

    if is_image and sender in RECENT_IMAGES:
        RECENT_IMAGES[sender]["answered_at"] = time.time()
    if intent == "human_handoff":
        # One short wait/team reply, then bot pauses this chat
        # (existing 1-minute HUMAN_PAUSED mechanism) so a human
        # can take over; other chats keep replying.
        HUMAN_PAUSED[sender] = time.time() + 60
    print("Sending reply...", flush=True)
    reply=re.sub(r"01337176925","",reply)
    if reply.startswith("ওয়ালাইকুমুস সালাম") or "whatsapp.com/channel" in reply:
        final = reply
    else:
        final = add_respect(reply, profile_name, sender=sender,
                            context=_ctx, customer_text=text)
    send_message(sender, final)
    _remember(sender,"business",final)
    print("Reply sent.", flush=True)


FEMALE_HINTS = ("fatema", "ayesha", "rahima", "nasrin", "sharmin", "sumaiya",
                "sadia", "priya", "rina", "mina", "akhi", "achin", "pakhi",
                "mim", "tania", "farhana", "shirin", "ruma", "nipa", "sultana",
                "begum", "khatun", "akter", "hafsa", "maliha", "sanjida",
                "nova", "khushi", "hadia", "afrina", "taskiya", "alisa")


_ADDRESS_TURN = {}  # sender -> replies sent (address rotation)


def _varied_address(reply, title, sender=None, context="",
                    customer_text=""):
    """Human address, never a fixed prefix (Sha Ali 15 Dec 17:20:
    every reply starting "হ্যালো স্যার" is wrong/fixed).

    First pure hi/hello may greet. Continuing conversation rotates
    জি স্যার / no title / হ্যাঁ স্যার / title at end / no title, so
    respect is present but natural and never re-greets each time.
    """
    reply = reply.strip()
    cust = re.sub(r"[^\w\u0980-\u09ff ]", " ",
                  (customer_text or "").lower()).strip()
    pure_hello = cust in ("hello", "hi", "hey", "হ্যালো", "হাই")
    continuing = "business:" in (context or "") or \
        _ADDRESS_TURN.get(sender, 0) > 0
    if sender:
        turn = _ADDRESS_TURN.get(sender, 0)
        _ADDRESS_TURN[sender] = turn + 1
    else:
        turn = 0
    if pure_hello and not continuing:
        return f"হ্যালো {title}, " + reply
    # A sorry that already carries the title is natural as-is.
    if reply.startswith(("দুঃখিত " + title, "সরি " + title)):
        return reply
    form = turn % 5
    if form == 0:
        return f"জি {title}, " + reply
    if form == 2:
        return f"হ্যাঁ {title}, " + reply
    if form == 3:
        # Title at the end of the first sentence, before any
        # link block, e.g. "অফিস মোহাম্মদপুর, স্যার।"
        if title in reply:
            return reply
        lines = reply.splitlines()
        for i, ln in enumerate(lines):
            if ln.strip() and not ln.strip().startswith(
                    ("http://", "https://")):
                m = re.search(r"([।!?])\s*$", ln)
                if m:
                    lines[i] = ln[:m.start()] + f", {title}" + m.group(1)
                else:
                    lines[i] = ln.rstrip() + f", {title}।"
                return "\n".join(lines)
        return reply
    return reply  # forms 1 and 4: no sir/ma'am this time


def add_respect(reply, name, sender=None, context="",
                customer_text=""):
    # Never address customer by name; address varies naturally
    # (see _varied_address) — no fixed "হ্যালো স্যার" prefix.
    # Keep owner name শাহ আলী when answering who the owner is.
    reply = reply.replace("শাহ আলী", "শা আলী")  # owner: Sha Ali, no H
    owner = "শা আলী" in reply and "মালিক" in reply
    if not owner:
        reply = re.sub(r"শা আলী,?\s*", "", reply)
    reply = re.sub(r"Ша Али!?\s*", "", reply)
    reply = re.sub(r"আসসালাম[ু] আলাইকুম[!।,]?\s*", "", reply)
    reply = re.sub(r"ওয়ালাইকুম আসসালাম[!।,]?\s*", "", reply)
    reply = re.sub(r"^(হ্যালো\s*)?(স্যার|ম্যাম)[!।,]?\s*", "", reply.strip())
    # Strip a customer name before Sir/Ma'am, but never eat a
    # sorry/correction word ("দুঃখিত স্যার, ভুল বুঝেছিলাম" must
    # keep its sorry — live correction replies lost it).
    if not owner:
        reply = re.sub(r"(?<!দুঃখিত )(?<!সরি )([\u0980-\u09FF]+\s+){1,2}(স্যার|ম্যাম)(?=[,।!])",
                       lambda m: m.group(0) if any(w in m.group(0) for w in
                           ("দুঃখিত","সরি","হ্যালো","ভুল")) else "", reply)
    title = "ম্যাম" if any(h in (name or "").lower() for h in FEMALE_HINTS) else "স্যার"
    if "কোন প্রোডাক্টটা" in reply or "?product=SKU-" in reply or "tawzoon.ai.studio/dashboard" in reply \
            or "tawzoon.ai.studio/orders" in reply \
            or "tawzoon.ai.studio/cart" in reply \
            or "tawzoon.ai.studio/login" in reply:
        # Exact product / one-click section reply: keep every
        # detail and the single correct link; address still varies.
        return _varied_address(reply.strip(), title, sender,
                               context, customer_text)
    url_lines = [ln.strip() for ln in reply.splitlines()
                 if ln.strip().startswith(("http://", "https://"))]
    if url_lines and "প্রথমে অ্যাপটা" not in reply:
        reply = "\n".join(ln for ln in reply.splitlines()
                          if ln.strip() not in url_lines)
    parts = reply.split("\n\nপ্রথমে অ্যাপটা")
    body = parts[0].strip()
    sents = re.split(r"(?<=[।!?])\s+", body)
    # Never truncate away the sorry / correction / second
    # answer / link explanation: keep up to 5 sentences
    # (was 3 — combined answers lost their tail live).
    kept = []
    for _s in sents:
        if len(kept) >= 5 and len(" ".join(kept)) > 400:
            break
        kept.append(_s)
        if len(" ".join(kept)) > 900:
            break
    body = " ".join(kept).strip()
    reply = body + (("\n\nপ্রথমে অ্যাপটা" + parts[1]) if len(parts) > 1 else "")
    if url_lines and "প্রথমে অ্যাপটা" not in reply:
        reply = reply.rstrip() + "\n" + "\n".join(url_lines)
    reply = re.sub(r",\s*([?!।])", r"\1", reply)
    reply = re.sub(r"\s+([?!।])", r"\1", reply)
    reply = re.sub(r"।+", "।", reply)
    reply = re.sub(r"^[\s,।!]+", "", reply)
    return _varied_address(reply, title, sender, context,
                           customer_text)



_PROTECTED_INTENTS = {
    "human_handoff", "kaj_reseller", "registration_help",
    "download_help", "moderator", "salary", "reference", "team",
    "money", "marketing", "app_help", "emergency", "who_are_you",
    "thanks", "smalltalk", "greeting", "dashboard_help",
    "orders_tracking", "cart_checkout", "balance_income",
    "courses_help", "campaign_video", "notifications_help",
    "profile_account", "create_website", "home_shop", "order_help",
    "product_page", "support_help", "withdraw", "login_help",
    "referral_help", "favorites_help", "categories_help",
    "all_products", "products_list", "products_work",
    "income_history",
}
_PROTECTED_TEXT = (
    "অনুমোদন", "ভেরিফাই", "approve", "office", "অফিস", "moderator",
    "মডারেটর", "customer", "কাস্টমার", "তথ্য", "pai nai", "পাই নাই",
    "malik", "মালিক কে", "founder", "assalamu", "salam", "সালাম",
    "order kivabe", "অর্ডার কিভাবে", "order korte", "অর্ডার করতে",
    "manush er sathe", "manusher sathe", "মানুষের সাথে", "মানুষ এর সাথে",
)


def _strict_sku_reply(code):
    """Exact live reply for a code, only if the returned product
    really carries that same code. None = no exact claim."""
    status, product = search_live_product_result("SKU-" + str(code))
    if status == "found" and product:
        wanted = normalize(code).replace(" ", "")
        got = normalize(product.get("sku")).replace(" ", "")
        if got in (wanted, "sku" + wanted):
            return format_product_reply(product)
    return None


def _strict_name_reply(name):
    """Exact live reply only when the catalog title equals the
    visible/caption title word for word (normalised). A subset or
    near match is a similar product and must never be claimed."""
    wanted = normalize(name)
    if not wanted:
        return None
    # Duplicate titles exist live ("Stylish Hoodie for Men" is
    # several SKUs): claim by name only when exactly ONE product
    # carries that exact title, else fall through to visual/SKU.
    exact = [p for p in fetch_catalog(name)
             if wanted in (normalize(p.get("name")),
                           normalize(p.get("name_bn")))]
    skus = {p.get("sku") for p in exact if p.get("sku")}
    if len(skus) == 1:
        return format_product_reply(exact[0])
    return None


def _ambiguous_screenshot_reply(candidates):
    lines = []
    for cand in candidates[:4]:
        label = cand.get("name") or ""
        if cand.get("sku"):
            label = (label + f" (কোড: SKU-{cand['sku']})").strip()
        if label:
            lines.append("- " + label)
    return ("ছবিটাতে কয়েকটা প্রোডাক্ট দেখা যাচ্ছে। কোন প্রোডাক্টটা "
            "জানতে চান, সেটার নাম বা কোডটা লিখে পাঠাবেন?\n"
            + "\n".join(lines))



VOICE_FAILS = {}  # sender -> (count, expiry)
VOICE_FAIL_TTL = 300

def _voice_fail_reply(sender):
    """1st fail: ask resend. 2nd different voice still failing:
    varied short reply + human handoff pause (never silence it
    like the old 5-min suppression did live). 3rd+: human has it."""
    now = time.time()
    count, expiry = VOICE_FAILS.get(sender, (0, 0))
    if expiry <= now: count = 0
    count += 1
    VOICE_FAILS[sender] = (count, now + VOICE_FAIL_TTL)
    if count == 1:
        return "ভয়েসটা ঠিকমতো শুনতে পাই নাই, আরেকবার পাঠাবেন?"
    if count == 2:
        HUMAN_PAUSED[sender] = now + 60
        return "দুঃখিত, এই ভয়েসটাও স্পষ্ট শুনতে পাচ্ছি না। একটু অপেক্ষা করুন, আমাদের টিম থেকে একজন সরাসরি শুনে জানাচ্ছে।"
    print("Voice fail 3rd+ — human handoff already sent.", flush=True)
    return None

def _voice_fail_reset(sender):
    VOICE_FAILS.pop(sender, None)

_CATEGORY_WORDS = {
    "hoodie": "হুডি", "হুডি": "হুডি", "jacket": "জ্যাকেট",
    "জ্যাকেট": "জ্যাকেট", "shirt": "শার্ট", "শার্ট": "শার্ট",
    "pant": "প্যান্ট", "প্যান্ট": "প্যান্ট", "panjabi": "পাঞ্জাবি",
    "পাঞ্জাবি": "পাঞ্জাবি", "shoes": "জুতা", "জুতা": "জুতা",
    "saree": "শাড়ি", "শাড়ি": "শাড়ি", "watch": "ঘড়ি",
    "ঘড়ি": "ঘড়ি", "bag": "ব্যাগ", "ব্যাগ": "ব্যাগ",
    "tshirt": "টি-শার্ট", "t-shirt": "টি-শার্ট",
    "threepiece": "থ্রি-পিস", "three piece": "থ্রি-পিস",
}

def _category_price_reply(text):
    """Category-only price/buy ask ("hoodie kinte chai dam
    koto"): price differs by design, so ask WHICH exact one —
    never the generic picture-search template, never invent
    a price. None = not a category-only ask."""
    low = (text or "").lower()
    for word, bn in _CATEGORY_WORDS.items():
        if word in low:
            return (f"{bn}র দাম ডিজাইন অনুযায়ী আলাদা হয়। কোন "
                    f"{bn}টা নিতে চান — ছবি, নাম বা কোডটা "
                    f"পাঠাবেন? তাহলে ওইটারই সঠিক দাম, সাইজ আর "
                    f"লিংক জানিয়ে দিচ্ছি। চাইলে নিজেও এখানে "
                    f"ঢুকে সব {bn} দেখতে পারবেন:\n"
                    "https://tawzoon.ai.studio/")
    return None

def find_product_reply(text, has_image=False, image_bytes=None, image_mime=None):
    """Exact live product reply, invalid-code reply, fallback, or None.

    Screenshot/photo order (Sha Ali: screenshot must be understood):
    1. caption SKU, then caption exact title;
    2. vision OCR of the screenshot — visible SKU first, then the
       visible exact title (main product; several products with no
       clear main one -> ask which, never guess);
    3. site visual search, exact match only.
    A similar product is never claimed at any step. An app/other
    screenshot (no product for sale) returns None so the AI layer
    answers from what the screenshot shows.
    Name/SKU/plain digits/link text: live public product endpoints.
    None = not a product query; normal FAQ/AI flow continues.
    """
    low = (text or "").lower()
    sku = extract_sku(text)
    if has_image:
        if sku:
            status, product = search_live_product_result(text)
            if status == "found" and product:
                return format_product_reply(product)
            if status == "not_found":
                return INVALID_SKU_REPLY
        elif len((text or "").split()) >= 2 and not is_image_followup(text) \
                and is_likely_product_query(text) \
                and detect_intent(text, has_image=True) not in _PROTECTED_INTENTS:
            reply = _strict_name_reply(text)
            if reply:
                return reply
        info = extract_screenshot_product_info(
            image_bytes=image_bytes, image_mime=image_mime,
            caption=text) or {}
        if info.get("kind") in ("app_ui", "other") and not (
                info.get("sku") or info.get("name")
                or info.get("candidates")):
            return None  # screenshot understood: not a product sale
        if info.get("ambiguous"):
            cand_skus = {c["sku"] for c in info.get("candidates") or []
                          if c.get("sku")}
            if len(cand_skus) == 1:
                # Grid of colour variants of ONE product: the
                # visible SKU is the answer, never ask/not-found.
                reply = _strict_sku_reply(cand_skus.pop())
                if reply:
                    return reply
            # Several products: try exact visual/category match
            # first; ask which only if that also fails.
            status, product, keywords = visual_search_live(
                image_bytes, image_mime)
            if status == "found" and product:
                return format_product_reply(product)
            return _ambiguous_screenshot_reply(info.get("candidates") or [])
        if info.get("sku"):
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply
            # Visible code not in TawZoon (or misread): try the
            # visible title, then visual — still exact only.
        if info.get("name") and not info.get("name_truncated"):
            reply = _strict_name_reply(info["name"])
            if reply:
                return reply
        status, product, keywords = visual_search_live(image_bytes, image_mime)
        if status == "found" and product:
            return format_product_reply(product)
        # STRICT: detected keywords / extracted names must never
        # claim a similar product as the pictured one.
        if status == "not_found":
            return EXACT_NOT_FOUND_REPLY
        return PRODUCT_FALLBACK
    if sku:
        status, product = search_live_product_result(text)
        if status == "found" and product:
            return format_product_reply(product)
        if status == "not_found":
            return INVALID_SKU_REPLY
        return PRODUCT_FALLBACK
    if any(word in low for word in _PROTECTED_TEXT):
        return None
    if detect_intent(text, has_image=has_image) in _PROTECTED_INTENTS:
        return None
    if not is_likely_product_query(text):
        return None
    status, product = search_live_product_result(text)
    if status == "found" and product:
        return format_product_reply(product)
    cues = ("dam", "price", "kinbo", "kinte", "nite chai", "nibo",
            "product", "দাম", "কিনব", "কিনতে", "নিতে চাই", "প্রোডাক্ট", "পণ্য")
    if any(cue in low for cue in cues):
        return _category_price_reply(text) or \
            _unidentified_product_ask("dam")
    return None



# --- Reply-quality routing (15 Dec, Sha Ali: bot must attentively
# understand voice/text + context, then reply to exactly that) ---
# Only unambiguous trained replies stay deterministic. Everything
# else goes to the AI first (full context, silent intent/emotion
# reasoning in ai.py) with the deterministic reply as fallback, and
# the exact correct link(s) appended by code — never by the AI.
# Product search/price/link above is untouched.
from faq import (REGISTER_LINK as _REG, DOWNLOAD_LINK as _DL,
                 GUIDE_LINK as _GUIDE, TAWZOON_SITE as _SITE,
                 LOGIN_LINK as _LOGIN, DASHBOARD_LINK as _DASH,
                 ORDERS_LINK as _ORDERS, CART_LINK as _CART)
_INTENT_LINKS = {
    "registration_help": [_REG, _GUIDE], "download_help": [_DL],
    "app_help": [_GUIDE], "marketing": [_DASH],
    "dashboard_help": [_DASH], "balance_income": [_DASH],
    "withdraw": [_DASH], "courses_help": [_DASH],
    "campaign_video": [_DASH], "notifications_help": [_DASH],
    "profile_account": [_DASH], "create_website": [_DASH],
    "referral_help": [_DASH], "income_history": [_DASH],
    "support_help": [_DASH], "orders_tracking": [_ORDERS],
    "cart_checkout": [_CART], "login_help": [_LOGIN],
    "products_list": [_SITE], "all_products": [_SITE],
    "categories_help": [_SITE], "favorites_help": [_SITE],
    "home_shop": [_SITE],
}
_WORK_LINK_INTENTS = {"kaj_reseller", "moderator", "salary", "money",
                      "team", "reference", "products_work"}
_DETERMINISTIC_INTENTS = {"human_handoff", "order_help", "emergency"}
_PURE_PHRASES = {
    "greeting": ("assalamu alaikum", "assalamualaikum", "আসসালামু আলাইকুম",
                 "salam", "সালাম", "hello", "হ্যালো", "hi", "হাই", "hey"),
    "thanks": ("thank you", "thanks", "ধন্যবাদ", "dhonnobad",
               "শুকরিয়া", "shukriya", "onek dhonnobad", "অনেক ধন্যবাদ"),
    "smalltalk": ("কেমন আছেন", "kemon achen", "kemon asen", "kamon asen",
                  "kamon achen", "কেমন আছো", "kemon acho", "how are you",
                  "how r you", "কি খবর", "ki khobor", "ভালো আছেন",
                  "bhalo achen", "শুভ সকাল", "শুভ রাত্রি", "good morning",
                  "good night", "আল্লাহ হাফেজ", "allah hafez", "bye",
                  "বিদায়", "আপনার নাম কি", "apnar nam ki", "কে আপনি",
                  "ke apni", "কি করেন", "ki koren"),
}
_ACK_ONLY = {"ok", "okay", "hmm", "acha", "আচ্ছা", "ঠিক আছে", "thik ache",
             "হুম", "👍"}


def _is_pure(text, phrases):
    """True when the message is ONLY those phrases (a greeting
    plus a real question is not pure and must reach the AI)."""
    rest = " " + re.sub(r"[^\w\u0980-\u09ff ]", " ",
                        (text or "").lower()) + " "
    for p in sorted(phrases, key=len, reverse=True):
        rest = rest.replace(" " + p + " ", " ")
    return not rest.strip()


def _with_links(reply, intent, text=""):
    if _no_pitch(text):
        # Office/scolding/correction/outside: strip any pitch
        # links the AI/fallback tried to add; answer stands.
        reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S)
        reply = "\n".join(ln for ln in reply.splitlines()
                          if not any(x in ln for x in (
                              "tawzoon.ai.studio/download",
                              "tawzoon.ai.studio/register",
                              "youtube.com/shorts"))).strip()
        # The asked section's own link still goes (dashboard,
        # orders...) — only work/pitch links are stripped.
        for link in _INTENT_LINKS.get(intent, []):
            if link not in reply:
                reply = reply.rstrip() + "\n" + link
        return reply
    if intent in _WORK_LINK_INTENTS:
        if LINKS_BLOCK in reply:
            return reply
        reply = re.sub(r"https?://\S+", "", reply)
        reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S).strip()
        if intent == "products_work":
            reply += "\n\nসব প্রোডাক্ট এখানে দেখতে পারবেন:\n" + _SITE
        return reply + "\n\n" + LINKS_BLOCK
    for link in _INTENT_LINKS.get(intent, []):
        if link not in reply:
            reply = reply.rstrip() + "\n" + link
    return reply


def _apply_overrides(text, reply, context=""):
    """Narrow trained overrides. Each fires only when the customer
    actually asked that thing — a keyword inside a longer question
    must never replace the answer to their real question. Exact
    product replies always win."""
    if "?product=SKU-" in reply or reply.strip() in (
            EXACT_NOT_FOUND_REPLY.strip(), INVALID_SKU_REPLY.strip()):
        return reply
    low = (text or "").lower()
    salam = any(w in low for w in ("assalamu", "salam")) or \
        "আসসালামু" in text or "সালাম" in text
    if any(w in low for w in ("অনুমোদন", "ভেরিফাই", "approve")) and any(
            w in low for w in ("kobe", "কবে", "hobe", "হবে", "korun",
                               "করুন", "kore den", "করে দেন", "chai",
                               "চাই", "?", "account", "অ্যাকাউন্ট")):
        reply = """ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। ধন্যবাদ স্যার, অ্যাকাউন্ট খোলার জন্য। আপনি একটু অপেক্ষা করুন, খুব শীঘ্রই আপনার অ্যাকাউন্টটি অনুমোদন করে দেওয়া হবে ইনশাআল্লাহ।

আপাতত এই চ্যানেলে যোগ দিন, সব ধরনের আপডেট পেয়ে যাবেন:
https://whatsapp.com/channel/0029Vb9dGzLFSAtAPMl13C2C"""
        return reply
    _office = _office_reply(text, context)
    if _office:
        # Combined ask: answer BOTH parts, never a pitch.
        # A pitch/generic reply is replaced outright; a real
        # answer to a second topic is kept and office added.
        _pitch = any(m in reply for m in (
            "tawzoon.ai.studio/download", "tawzoon.ai.studio/register",
            "youtube.com/shorts", "রিসেলিং করে আয়",
            "রিসেলিং কাজ সম্পর্কে")) or \
            any(m in reply for m in _GENERIC_CLARIFY)
        if _pitch or len(reply.strip()) < 40:
            reply = _office
        elif "মোহাম্মদপুর" not in reply:
            reply = reply.rstrip() + " " + _office
    elif ("pai nai" in low or "পাই নাই" in text) and (
            _is_pure(text, ("pai nai", "পাই নাই", "link", "লিংক"))
            or "link" in low or "লিংক" in text
            or "download" in context or "register" in context):
        reply = "দুঃখিত, আবার পাঠিয়ে দিচ্ছি।\n\n" + LINKS_BLOCK
    elif any(w in low for w in ("malik ke", "মালিক কে", "founder ke",
                                "owner ke", "মালিকের নাম", "কার অ্যাপ",
                                "kar app")):
        reply = "TawZoon অ্যাপের মালিক শা আলী।"
    elif any(w in low for w in ("tottho", "তথ্য", "ki ki nibo",
                                "কি কি নিব", "কী কী নিব", "info ki",
                                "information ki")) and any(
            w in low for w in ("customer", "কাস্টমার", "tottho", "তথ্য")):
        reply = ("কাস্টমারের কাছ থেকে এই তথ্যগুলো নিন:\n\nনাম:\n"
                 "মোবাইল নাম্বার:\nজেলা:\nথানা/উপজেলা:\nগ্রাম/এলাকা:\n"
                 "বাসা/হোল্ডিং:\nপ্রোডাক্টের নাম:\nপরিমাণ:")
    elif low.strip() in ("order", "অর্ডার"):
        reply = intent_reply("order_help")
    if salam and not reply.startswith("ওয়ালাইকুমুস সালাম"):
        if _is_pure(text, _PURE_PHRASES["greeting"]):
            return ("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। কেমন আছেন? "
                    "TawZoon নিয়ে কি জানতে চান?")
        # Salam plus a real question: return the salam AND answer it.
        reply = "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ।\n" + reply
    return reply


# --- Short negative / frustration / vague words (live 15 Dec:
# "kisu / na / faltu / jotosob" got the SAME generic clarify
# 5x). Acknowledge like a human, ask ONE specific help question
# once (from context topic), then vary — never repeat clarify. ---
_GENERIC_CLARIFY = ("পরিষ্কার করে বলবেন", "কোন বিষয়ে জানতে চাচ্ছেন",
                    "আরেকটু পরিষ্কার", "বুঝতে পারলাম না")
_FRUSTRATION = {
    "refusal": ("na", "naa", "না", "নাহ", "kichu na", "kisu na",
                "কিছু না", "chai na", "চাই না", "lagbe na", "লাগবে না",
                "hobe na", "হবে না", "na na", "না না", "dorkar nai",
                "দরকার নাই", "thak", "থাক"),
    "bad": ("faltu", "ফালতু", "baje", "বাজে", "kharap", "খারাপ",
            "baje service", "বাজে সার্ভিস", "khub baje", "খুব বাজে",
            "service baje", "সার্ভিস বাজে", "khub baje service",
            "service khub baje", "ekdom faltu", "ekdom baje", "valo na", "bhalo na",
            "ভালো না", "useless", "rubbish", "faltu service"),
    "annoyed": ("jotosob", "joto sob", "যতসব", "dhur", "ধুর",
                "birokto", "বিরক্ত", "biroktikor", "বিরক্তিকর",
                "pagol naki", "পাগল নাকি"),
    "vague": ("kisu", "kichu", "কিছু", "ki", "কি", "কী", "emni",
              "এমনি", "hmm ki"),
}
_QUESTION_WORDS = ("kivabe", "কিভাবে", "keno", "কেন", "koto", "কত",
                   "kobe", "কবে", "kothay", "কোথায়", "ki hobe",
                   "কি হবে", "kotha", "কথা")

def _norm_short(text):
    return re.sub(r"[^\w\u0980-\u09ff ]", " ",
                  (text or "").lower()).strip()

def _frustration_kind(text):
    t = " ".join(_norm_short(text).split())
    if not t or len(t.split()) > 6:
        return None
    if any(w in t for w in _QUESTION_WORDS) and t not in ("ki", "কি", "কী"):
        return None  # a real question, not pure frustration
    for kind, phrases in _FRUSTRATION.items():
        if t in phrases:
            return kind
    return None

def _topic_ask(text, context):
    """One SPECIFIC help question from the conversation topic."""
    blob = ((text or "") + " " + (context or "")).lower()
    if any(w in blob for w in ("hoodie", "হুডি", "product", "প্রোডাক্ট",
            "dam", "দাম", "price", "ছবি", "photo", "sku", "কোড")):
        return "কোন প্রোডাক্টটার কথা বলছেন — ছবি, নাম বা কোডের যেকোনো একটা বললেই ওইটাই দেখে জানাচ্ছি।"
    if any(w in blob for w in ("order", "অর্ডার", "delivery",
            "ডেলিভারি", "ferot", "ফেরত", "return", "রিটার্ন")):
        return "অর্ডারটার নাম্বার বা এখন কি অবস্থায় আছে সেটা বললেই ওইটাই চেক করে জানাচ্ছি।"
    if any(w in blob for w in ("account", "অ্যাকাউন্ট", "register",
            "রেজিস্ট্রেশন", "login", "লগইন", "download", "ডাউনলোড",
            "app", "অ্যাপ")):
        return "কোন ধাপটায় আটকে আছেন — অ্যাকাউন্ট খোলা, লগইন, নাকি ডাউনলোড?"
    if any(w in blob for w in ("balance", "ব্যালেন্স", "withdraw",
            "উত্তোলন", "taka", "টাকা", "commission", "কমিশন")):
        return "টাকার কোন বিষয়টা — ব্যালেন্স, কমিশন, নাকি টাকা তোলা?"
    if any(w in blob for w in ("kaj", "কাজ", "resell", "রিসেল",
            "income", "ইনকাম", "link", "লিংক")):
        return "কাজের কোন অংশটা জানতে চান — শুরু করা, প্রোডাক্ট শেয়ার, নাকি অর্ডার করা?"
    return "কোন বিষয়টা নিয়ে বলছেন — প্রোডাক্ট, অর্ডার, নাকি কাজ?"

def _prior_clarifies(context):
    ctx = context or ""
    return sum(ctx.count(m) for m in _GENERIC_CLARIFY) + \
        ctx.count("কোন প্রোডাক্টটার কথা") + ctx.count("কোন বিষয়টা নিয়ে") + \
        ctx.count("জোর করব না") + ctx.count("বাড়তি কথা বলব না")

_VARIED_AFTER = (
    "ঠিক আছে, আমি জোর করব না। আপনি যখন বলবেন, তখনই ওই বিষয়টা ধরে সাহায্য করব।",
    "আচ্ছা, বাড়তি কথা বলছি না। দরকার হলে শুধু বিষয়টার নাম বললেই হবে।",
    "বুঝছি। আমি এখানেই আছি — যেটা লাগবে সেটা বললেই সরাসরি ওই কাজটাই করে দেব।",
    "ঠিক আছে, থামলাম। পরে মনে হলে এক লাইনে বলবেন, আমি বুঝে নেব।",
)


# --- Correction / misunderstood (Sha Ali 15 Dec: if the bot
# made a mistake, say sorry specifically, accept the
# correction, then give the corrected answer — supersedes
# the old no-sorry rule for actual mistakes only). ---
_CORRECTION_MARKERS = (
    "bhul bujh", "vul bujh", "ভুল বুঝ", "bhul bujhso", "vul bujhso",
    "ami oita boli nai", "ami eta boli nai", "oita na", "eta na",
    "ওইটা না", "এইটা না", "ami bolchi", "ami bolchilam",
    "ami bolsi", "আমি বলছি", "আমি বলছিলাম", "na bhai", "না ভাই",
    "bujho nai", "bujhla na", "বুঝো নাই", "বুঝলা না",
    "bangla bujho na", "বাংলা বুঝো না", "kotha bujho na",
    "কথা বুঝো না", "ulta palta", "উল্টা পাল্টা", "ultapalta",
    "vul reply", "bhul reply", "ভুল রিপ্লাই", "vul uttor",
    "bhul uttor", "ভুল উত্তর", "reply diso", "রিপ্লাই দিছো",
    "reply dila", "রিপ্লাই দিলা", "ki reply", "কি রিপ্লাই",
)
def _is_correction(text):
    low = (text or "").lower()
    if any(m in low for m in _CORRECTION_MARKERS):
        return True
    # "na bhai kaj na, product dam" style: negation of one
    # topic + naming another.
    return bool(re.search(r"\b(na|না)\b[^.?!]{0,30}\b(na|না)\b", low)
                and any(w in low for w in
                        ("product","প্রোডাক্ট","dam","দাম","office",
                         "অফিস","order","অর্ডার","balance","ব্যালেন্স")))

def _sorry_prefix(text, context=""):
    if "ভুল বুঝ" in (text or "") or "bhul bujh" in (text or "").lower() \
            or "vul bujh" in (text or "").lower():
        return "দুঃখিত, আমি ভুল বুঝেছিলাম। "
    return "দুঃখিত, ঠিকমতো বুঝতে পারি নাই। "

def _unidentified_product_ask(kind="ache"):
    """No picture/name/code yet: FIRST nicely ask for the
    picture (link WILL be given once identified), and offer
    the home search link as the self-serve option. Never
    dump a link alone as if we understood which product."""
    if kind == "dam":
        lead = ("কোন প্রোডাক্টটার দাম জানতে চান — ওইটার ছবি, "
                "নাম বা কোডটা পাঠাবেন? পেলেই খুঁজে সঠিক দাম "
                "আর লিংকটা জানিয়ে দিচ্ছি।")
    else:
        lead = ("কোন প্রোডাক্টটার কথা বলছেন — ওইটার ছবি, নাম "
                "বা কোডটা পাঠাবেন? পেলেই খুঁজে আছে কিনা আর "
                "সঠিক লিংকটা জানিয়ে দিচ্ছি।")
    return (lead + " চাইলে নিজেও এখানে ঢুকে নাম, কোড বা ছবি "
            "দিয়ে খুঁজতে পারবেন:\nhttps://tawzoon.ai.studio/")

def _correction_reply(text, context=""):
    """Deterministic corrected answer for known topics;
    None = let the AI answer (bot then ensures the sorry)."""
    if not _is_correction(text):
        return None
    low = (text or "").lower()
    sorry = _sorry_prefix(text, context)
    if any(w in low for w in ("office", "অফিস", "ofis")):
        office = _office_reply(text, context)
        if office:
            return sorry + office
        return sorry + "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।"
    if any(w in low for w in ("product", "প্রোডাক্ট", "dam", "দাম",
            "price", "hoodie", "হুডি", "ache", "আছে", "kinbo",
            "কিনব", "nibo", "নিব")):
        cat = _category_price_reply(text)
        if cat:
            return sorry + "কাজের কথা বলি নাই আর। " + cat
        kind = "dam" if any(w in low for w in ("dam","দাম","price")) else "ache"
        return sorry + "কাজের কথা বলি নাই আর। " + _unidentified_product_ask(kind)
    return None  # other topics: AI answers, _ensure_sorry adds sorry

def _ensure_sorry(reply, text, context=""):
    """Correction/complaint replies must carry a specific
    sorry; add one if the AI/fallback forgot it."""
    if not reply or not (_is_correction(text)
                         or _frustration_kind(text) in ("bad","annoyed")):
        return reply
    if any(w in reply for w in ("দুঃখিত", "সরি", "sorry")):
        return reply
    return _sorry_prefix(text, context) + reply.lstrip()

# --- Office / scolding / outside-topic (Sha Ali A-Z, 15 Dec
# 17:25: follow EVERY word; office voice got a reselling pitch
# because the transcript wording missed the narrow gate and
# "ki kaj" hijacked it into kaj_reseller. These route BEFORE
# intent/AI, so no pitch is ever generated for them. ---
_OFFICE_WORDS = ("office", "অফিস", "ofis")
_OFFICE_LOCATION = ("kothay", "kothai", "কোথায়", "কই", "koi",
                    "address", "ঠিকানা", "location", "লোকেশন",
                    "kon jaygay", "কোন জায়গায়", "jayga", "জায়গা",
                    "ache", "আছে", "ase", "আসে", "khane", "খানে",
                    "mohammadpur", "মোহাম্মদপুর")
_OFFICE_WORK = ("ki kaj", "কি কাজ", "কী কাজ", "kaj koren",
                "কাজ করেন", "kaj koro", "কাজ করো", "kaj kore",
                "কাজ করে", "kaj hoy", "কাজ হয়", "ki koren",
                "কি করেন", "কী করেন", "ki koro", "কি করো",
                "ekhane ki", "এখানে কি", "এখানে কী", "apnara ki",
                "আপনারা কি", "আপনারা কী", "kaj ki", "কাজ কি",
                "কাজ কী", "kajta ki", "কাজটা কি", "ki dhoroner kaj",
                "কি ধরনের কাজ", "resell", "রিসেল", "kaj niye",
                "কাজ নিয়ে")
_EXPLICIT_JOIN = ("kaj korte chai", "কাজ করতে চাই", "kaj chai",
                  "কাজ চাই", "join korte", "join korbo", "যোগ দিতে",
                  "যোগ দিব", "shuru korte", "শুরু করতে",
                  "kivabe shuru", "কিভাবে শুরু", "কীভাবে শুরু",
                  "account khul", "অ্যাকাউন্ট খুল", "register",
                  "রেজিস্ট্রেশন", "download", "ডাউনলোড",
                  "link den", "link din", "লিংক দেন", "লিংক দিন",
                  "office e giye kaj", "অফিসে গিয়ে কাজ",
                  "office theke kaj", "অফিস থেকে কাজ",
                  "kaj shuru", "কাজ শুরু", "reseller hote",
                  "রিসেলার হতে")
_OTHER_TOPIC = ("balance", "ব্যালেন্স", "order", "অর্ডার", "dam",
                "দাম", "product", "প্রোডাক্ট", "dashboard",
                "ড্যাশবোর্ড", "withdraw", "উত্তোলন", "delivery",
                "ডেলিভারি", "hoodie", "হুডি", "price", "cart",
                "কার্ট", "login", "লগইন", "password", "পাসওয়ার্ড")

def _explicit_join(text):
    low = (text or "").lower()
    return any(w in low for w in _EXPLICIT_JOIN)

def _office_ask(text):
    """'both' / 'office' / None. Any office mention with a
    location or work cue, in any Bangla/Banglish wording a
    voice transcript may produce — unless they explicitly
    want to join/start (then work links are correct)."""
    low = (text or "").lower()
    if not any(w in low for w in _OFFICE_WORDS):
        return None
    if _explicit_join(text):
        return None
    if any(w in low for w in _OFFICE_WORK):
        return "both"
    if any(w in low for w in _OFFICE_LOCATION):
        return "office"
    return None

_OFFICE_BOTH = (
    "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ। এখানে মূলত "
    "রিসেলিংয়ের কাজ হয় — প্রোডাক্ট শেয়ার করে অর্ডার নেওয়া, "
    "আর রেফারেন্সে কেউ যোগ দিলে রেফারেন্স ইনকামও হয়।",
    "অফিসটা মোহাম্মদপুর, ঢাকা, বাংলাদেশে। এখান থেকে "
    "রিসেলিংয়ের কাজটাই চলে — প্রোডাক্ট শেয়ার করে অর্ডার "
    "নেওয়া, সাথে রেফারেন্স ইনকামও আছে।",
    "মোহাম্মদপুর, ঢাকা, বাংলাদেশ — ওখানেই আমাদের অফিস। "
    "কাজ বলতে রিসেলিং আর রেফারেন্স ইনকাম, এই দুইটাই "
    "এখানে চলে।",
)
_OFFICE_ONLY = (
    "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।",
    "অফিসটা মোহাম্মদপুর, ঢাকা, বাংলাদেশে।",
)

def _office_reply(text, context=""):
    kind = _office_ask(text)
    if not kind:
        return None
    # Vary the wording on repeat asks — never the same saved
    # line twice in one conversation.
    seen = (context or "").count("মোহাম্মদপুর")
    variants = _OFFICE_BOTH if kind == "both" else _OFFICE_ONLY
    return variants[seen % len(variants)]

_SCOLD_MARKERS = ("vul reply", "bhul reply", "ভুল রিপ্লাই",
                  "vul uttor", "bhul uttor", "ভুল উত্তর",
                  "ulta palta reply", "উল্টা পাল্টা রিপ্লাই",
                  "ki reply diso", "কি রিপ্লাই দিছো",
                  "faltu service", "ফালতু সার্ভিস",
                  "baje service", "বাজে সার্ভিস",
                  "service kharap", "সার্ভিস খারাপ",
                  "service faltu", "service baje",
                  "tumi vul", "তুমি ভুল", "apni vul",
                  "ekdom faltu", "একদম ফালতু")
def _is_scolding(text):
    low = (text or "").lower()
    return any(w in low for w in _SCOLD_MARKERS)

def _scolding_reply(text, context=""):
    """Customer scolds us: understand, specific sorry, then
    correct — in their topic. No pitch, no links, no repeat."""
    if not _is_scolding(text):
        return None
    office = _office_reply(text, context)
    if office:
        return "দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম। " + office
    low = (text or "").lower()
    if any(w in low for w in ("product", "প্রোডাক্ট", "dam",
            "দাম", "hoodie", "হুডি", "price")):
        return ("দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম — ওটা বাদ "
                "দিন। " + _unidentified_product_ask(
                    "dam" if any(w in low for w in
                    ("dam", "দাম", "price")) else "ache"))
    seen = (context or "").count("ভুল রিপ্লাই দিয়ে ফেলেছিলাম")
    variants = (
        "দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম — ওটা বাদ দিন। "
        + _topic_ask(text, context),
        "সরি, আগের উত্তরটা ঠিক হয় নাই। ঠিক করে বলছি — "
        + _topic_ask(text, context),
    )
    return variants[seen % len(variants)]

_OUTSIDE_WEATHER = ("weather", "abhawa", "আবহাওয়া", "brishti",
                    "বৃষ্টি", "rod uthbe", "রোদ উঠবে", "gorom porbe",
                    "গরম পড়বে", "thanda porbe", "ঠান্ডা পড়বে")
_OUTSIDE_KHELA = ("khela", "খেলা", "cricket", "ক্রিকেট",
                  "football", "ফুটবল", "match", "ম্যাচ", "score",
                  "স্কোর", "bangladesh jitbe", "বাংলাদেশ জিতবে")
def _outside_reply(text, context=""):
    """Outside-TawZoon talk stays in that topic: honest, no
    invented live weather/score, never dragged to a pitch.
    Other outside topics go to the AI (prompt + validation
    enforce the same rule there)."""
    low = (text or "").lower()
    if _explicit_join(text) or any(w in low for w in _OTHER_TOPIC):
        return None
    if any(w in low for w in _OUTSIDE_WEATHER):
        return ("আজকের আবহাওয়ার ঠিক খবরটা এই মুহূর্তে আমার কাছে "
                "নাই, ভুলভাল বলতে চাই না। বাইরে বের হলে ছাতাটা "
                "সাথে রাখলে নিশ্চিন্ত থাকতে পারবেন।")
    if any(w in low for w in _OUTSIDE_KHELA):
        return ("খেলার লাইভ খবরটা এই মুহূর্তে আমার কাছে নাই, "
                "ভুল স্কোর বলতে চাই না। কোন খেলার কথা বলছেন — "
                "ক্রিকেট, না ফুটবল?")
    return None

def _no_pitch(text):
    """True when work links/pitch must never be appended:
    office ask, scolding, correction, outside topic — unless
    the customer explicitly wants to join/start."""
    if _explicit_join(text):
        return False
    return bool(_office_ask(text) or _is_scolding(text)
                or _is_correction(text) or _outside_reply(text))

def _frustration_reply(text, context=""):
    kind = _frustration_kind(text)
    if not kind:
        return None
    prior = _prior_clarifies(context)
    if prior >= 1:
        # Specific help was already asked once: vary, never
        # repeat the same clarify/question again.
        for i in range(len(_VARIED_AFTER)):
            cand = _VARIED_AFTER[(prior - 1 + i) % len(_VARIED_AFTER)]
            if cand not in (context or ""):
                return cand
        return _VARIED_AFTER[prior % len(_VARIED_AFTER)]
    ask = _topic_ask(text, context)
    if kind == "refusal":
        return "ঠিক আছে, ওটা বাদ দিলাম — জোর করব না। " + ask
    if kind == "bad":
        return "বুঝছি, সার্ভিসটা বাজে লেগেছে — দুঃখিত। " + ask
    if kind == "annoyed":
        return "দুঃখিত, বিরক্ত করে ফেললাম। বাড়তি কথা বলব না — " + ask
    return "আচ্ছা, কিছু একটা বলতে চাইছেন বুঝছি। " + ask

def _de_generic(reply, text, context=""):
    """Never send the generic clarify, and never repeat it:
    swap it for a context-specific ask once, then varied."""
    if not reply or not any(m in reply for m in _GENERIC_CLARIFY):
        return reply
    fr = _frustration_reply(text, context)
    if fr:
        return fr
    if _prior_clarifies(context) >= 1:
        for cand in _VARIED_AFTER:
            if cand not in (context or ""):
                return cand
    return "আচ্ছা, বুঝছি। " + _topic_ask(text, context)


# --- Short messy Banglish follow-ups (Sha Ali live 15 Dec
# 18:16: hi / k apny / bujlam na / many ki / assa bujsi
# akhone ki hoy all got big saved rule lines). Normalise the
# abbreviations, then answer THAT short point from context
# in 1-2 human sentences — never frustration/unknown lines. ---
_MESSY_TOKENS = {
    "k": "ke", "apny": "apni", "apne": "apni",
    "bujlam": "bujhlam", "bujhlamna": "bujhlam na",
    "bujhi": "bujhi", "bujsi": "bujhsi", "bujchi": "bujhsi",
    "bujhsi": "bujhsi", "assa": "accha", "acha": "accha",
    "akhone": "ekhon", "akhon": "ekhon", "ekhone": "ekhon",
}
def _normalize_messy(text):
    t = " ".join(_norm_short(text).split())
    # "many ki" = mane ki (only with ki; English "many" alone
    # is not touched), "ki hoy/hobe" kept as the now-what ask.
    t = re.sub(r"\bmany\s+ki\b", "mane ki", t)
    t = re.sub(r"\bmane\s+ki\b", "mane ki", t)
    return " ".join(_MESSY_TOKENS.get(w, w) for w in t.split())

def _last_business(context):
    lines = [ln[len("business:"):].strip()
             for ln in (context or "").splitlines()
             if ln.startswith("business:")]
    return lines[-1] if lines else ""

def _explain_previous(context="", mane=False):
    """Explain the last point simply, ask which part — short,
    from the actual last topic, never a big rule reply."""
    last = _last_business(context)
    blob = ((context or "") + " " + last).lower()
    lead = "মানে " if mane else "সহজ করে বলি — "
    if any(w in last for w in ("TawZoon টিম থেকে", "টিম থেকে বলছি")):
        body = "আমি TawZoon টিমের মানুষ, আপনার কথা শুনে সাহায্য করছি।"
        ask = "কোন অংশটা আরেকবার বলব?"
    elif "?product=SKU-" in last or "প্রোডাক্টটা পেয়েছি" in last:
        body = "ওই প্রোডাক্টটাই পাওয়া গেছে, দাম আর লিংক ওপরে দিয়েছি।"
        ask = "কোনটা বুঝেন নাই — দাম, সাইজ, নাকি অর্ডার?"
    elif any(w in blob for w in ("hoodie", "হুডি", "product",
            "প্রোডাক্ট", "dam", "দাম", "ছবি")):
        body = "কোন প্রোডাক্টটা, সেটা জানলেই ওইটার দাম আর লিংক বলতে পারব।"
        ask = "ছবি, নাম বা কোড — কোনটা পাঠাতে পারবেন?"
    elif "মোহাম্মদপুর" in last:
        body = "অফিস মোহাম্মদপুরে, ওখানে রিসেলিংয়ের কাজ চলে।"
        ask = "কোন অংশটা আরেকবার বলব — ঠিকানা, নাকি কাজটা?"
    elif any(w in blob for w in ("order", "অর্ডার", "delivery",
            "ডেলিভারি")):
        body = "অর্ডারের বিষয়টাই বলছিলাম।"
        ask = "কোন অংশটা বুঝেন নাই — অর্ডার করা, নাকি ডেলিভারি?"
    elif last:
        # Shorten the actual last point, strip links/address.
        s = re.sub(r"https?://\S+", "", last)
        s = re.sub(r"^(জি|হ্যাঁ|হ্যালো)\s*(স্যার|ম্যাম),?\s*", "", s)
        s = re.split(r"(?<=[।!?])\s+", s.strip())[0].strip()
        if len(s) > 110:
            s = s[:110].rsplit(" ", 1)[0] + "…"
        body = s if s.endswith(("।", "?", "!")) else s + "।"
        ask = "কোন অংশটা বুঝেন নাই?"
    else:
        body = "আগের কথাটাই সহজ করে আবার বলছি।"
        ask = "কোন বিষয়টা থেকে শুরু করব — প্রোডাক্ট, অর্ডার, নাকি কাজ?"
    return lead + body + " " + ask

def _short_followup_reply(text, context=""):
    """Identity / didn't-understand / mane ki / now-what,
    in messy Banglish or Bangla. None = not one of these."""
    t = _normalize_messy(text)
    if not t or len(t.split()) > 7:
        return None
    if t in ("ke apni", "ke tumi", "apni ke", "tumi ke",
             "কে আপনি", "কে তুমি", "আপনি কে", "তুমি কে",
             "apnar nam ki", "আপনার নাম কি"):
        return "আমি TawZoon টিম থেকে বলছি, আপনার কথা শুনে সাহায্য করছি।"
    if t in ("mane ki", "mane", "মানে কি", "মানে কী", "মানে"):
        return _explain_previous(context, mane=True)
    if t in ("bujhlam na", "bujhi nai", "bujhi na",
             "bujhlamna", "bujhsi na", "বুঝলাম না", "বুঝি নাই",
             "বুঝি না", "বুঝতে পারি নাই", "bujhina") or \
            re.fullmatch(r"(accha )?(bujhlam na|bujhi nai)", t):
        return _explain_previous(context)
    if re.fullmatch(r"(accha )?(bujhsi|bujhi) ekhon ki (hoy|hobe)", t) or \
            t in ("ekhon ki hoy", "ekhon ki hobe", "এখন কি হয়",
                  "এখন কী হবে", "tarpor ki", "তারপর কি"):
        blob = (context or "").lower()
        if "?product=sku-" in blob or "প্রোডাক্টটা পেয়েছি" in blob:
            return ("এখন ওই প্রোডাক্টটা নিতে চাইলে সাইজটা বলুন, "
                    "অর্ডারের ধাপটা বলে দিচ্ছি।")
        if any(w in blob for w in ("hoodie", "হুডি", "product",
                "প্রোডাক্ট", "dam", "দাম")):
            return ("এখন প্রোডাক্টটার ছবি, নাম বা কোডটা পাঠালেই "
                    "ওইটার দাম আর লিংক জানিয়ে দিচ্ছি।")
        if any(w in blob for w in ("order", "অর্ডার")):
            return "এখন অর্ডার নাম্বারটা দিলেই অবস্থাটা চেক করে জানাচ্ছি।"
        return ("এখন বলুন কোনটা জানতে চান — প্রোডাক্টের দাম, "
                "নাকি কাজটা কিভাবে শুরু করবেন?")
    return None


def build_reply(text, has_image=False, image_bytes=None, image_mime=None, context=""):
    if not has_image:
        _sf = _short_followup_reply(text, context)
        if _sf:
            return _sf
        _cr = _correction_reply(text, context)
        if _cr:
            return _cr
        _fr = _frustration_reply(text, context)
        if _fr:
            return _fr
        _sc = _scolding_reply(text, context)
        if _sc:
            return _sc
        # Office ask routes before intent/AI: "ki kaj" must
        # never hijack it into a reselling pitch. A second
        # topic in the same message goes to AI + override
        # merge so both parts still get answered.
        if not any(w in (text or "").lower() for w in _OTHER_TOPIC):
            _of = _office_reply(text, context)
            if _of:
                return _of
            _out = _outside_reply(text, context)
            if _out:
                return _out
    product_reply = find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime)
    if product_reply:
        return product_reply
    intent = detect_intent(text, has_image=has_image)
    if intent in ("product_buy", "product_price") and not has_image \
            and not any(w in (text or "").lower() for w in
                        ("delivery", "ডেলিভারি", "showroom", "শোরুম")):
        return _category_price_reply(text) or \
            _unidentified_product_ask("dam")
    if is_availability_question(text) and not has_image:
        # Recent/quoted photo is searched in handle_message
        # (has_image=True there); reaching here means truly
        # no picture/name/code yet — ask first, link given.
        if "recently shared a product photo" in (context or ""):
            return ("ছবিটা দেখছি, একটু অপেক্ষা করুন — ওই "
                    "প্রোডাক্টটাই খুঁজে জানাচ্ছি।")
        return _unidentified_product_ask("ache")
    _low = (text or "").lower()
    if not has_image and any(w in _low for w in
            ("product ta ache", "product ache", "প্রোডাক্টটা আছে",
             "প্রোডাক্ট আছে", "ei product", "এই প্রোডাক্ট")) and \
            not any(w in _low for w in ("ki ki", "কি কি", "কী কী")):
        return _unidentified_product_ask("ache")
    if has_image and intent == "screenshot":
        reply, provider = get_ai_reply(
            text or "Customer sent this screenshot. Explain in Bangla "
                    "what this screen shows and help with it.",
            image_bytes=image_bytes, image_mime=image_mime, context=context)
        if reply:
            print(f"Answered by {provider} (screenshot).", flush=True)
            return reply
        return intent_reply(intent)
    if (text or "").strip().lower().strip("!.। ") in _ACK_ONLY or \
            _normalize_messy(text) in ("accha", "accha bujhsi",
                                       "bujhsi", "ঠিক আছে বুঝছি"):
        return "ঠিক আছে। আর কিছু জানতে চাইলে বলবেন, আমি আছি।"
    if intent in _PURE_PHRASES and _is_pure(text, _PURE_PHRASES[intent]):
        if intent == "greeting" and "business:" in (context or ""):
            # Mid-conversation hi/hello: short, varied, NO
            # re-welcome / reselling pitch (live 18:16 fail).
            _seen = (context or "").count("business:")
            return ("বলুন, শুনছি।", "আছি, বলুন।",
                    "শুনছি, বলুন।")[_seen % 3]
        return intent_reply(intent)
    if intent in _DETERMINISTIC_INTENTS:
        return intent_reply(intent)
    if intent in _PURE_PHRASES:
        intent = "unknown"  # greeting/thanks + real question: AI answers it
    reply, provider = get_ai_reply(text, image_bytes=image_bytes,
                                   image_mime=image_mime, context=context)
    if reply:
        print(f"Answered by {provider} (intent={intent}).", flush=True)
        return _ensure_sorry(
            _with_links(_de_generic(reply, text, context), intent, text),
            text, context)
    print(f"AI unavailable, FAQ fallback (intent={intent}).")
    if intent == "unknown" and any(
            w in (text or "").lower() for w in
            ("hello", "হ্যালো", "salam", "সালাম", "assalamu",
             "আসসালামু", "thanks", "ধন্যবাদ")):
        # Greeting/thanks + real question, AI down: answer the
        # question topic specifically, never greeting pitch.
        fallback = _topic_ask(text, context)
    else:
        fallback = intent_reply(intent) if intent != "unknown" \
            else faq_reply(text, has_image=has_image)
    return _ensure_sorry(
        _with_links(_de_generic(fallback, text, context), intent, text),
        text, context)


def _post(payload):
    if not WHATSAPP_TOKEN:
        print("WHATSAPP_TOKEN not set — cannot send.")
        return False
    try:
        r = requests.post(f"{GRAPH}/{PHONE_NUMBER_ID}/messages",
                          headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}",
                                   "Content-Type": "application/json"},
                          json=payload, timeout=15)
    except requests.RequestException as e:
        print(f"Could not reach Meta: {e}")
        return False
    if r.status_code == 200:
        return True
    print(f"Meta refused ({r.status_code}): {r.text[:300]}")
    return False


def mark_read_typing(message_id):
    if not message_id:
        return
    _post({"messaging_product": "whatsapp", "status": "read",
           "message_id": message_id,
           "typing_indicator": {"type": "text"}})


def send_message(recipient, text):
    return _post({"messaging_product": "whatsapp", "recipient_type": "individual",
                  "to": recipient, "type": "text",
                  "text": {"preview_url": True, "body": text[:4096]}})


if __name__ == "__main__":
    if not VERIFY_TOKEN or not WHATSAPP_TOKEN:
        print("ERROR: VERIFY_TOKEN and WHATSAPP_TOKEN must be set "
              "(see .env.example / README.md). Sha Ali pastes them himself.")
        sys.exit(1)
    print(f"TawZoon WhatsApp Bot starting... Phone Number ID: {PHONE_NUMBER_ID}")
    app.run(host="0.0.0.0", port=PORT)
