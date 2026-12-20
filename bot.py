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
import json
import os
import re
import sys
import tempfile
import threading
import time
from collections import deque

import requests
from dotenv import load_dotenv
from flask import Flask, request

from ai import (get_ai_reply, extract_screenshot_product_info,
                classify_clear_nonproduct_picture,
                transcribe_audio, DELIVERY_CHARGE_REPLY,
                _delivery_charge_ask, _delivery_charge_complete)
from product_search import (EXACT_NOT_FOUND_REPLY,
                            FALLBACK_REPLY as PRODUCT_FALLBACK,
                            INVALID_SKU_REPLY, extract_sku, normalize,
                            format_product_reply, is_likely_product_query,
                            search_live_product, search_live_product_result,
                            visual_search_live, fetch_catalog)
from faq import detect_intent, intent_reply, LINKS_BLOCK

load_dotenv()

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
APP_SECRET = os.getenv("APP_SECRET", "")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "939894912539389")
PORT = int(os.getenv("PORT", "5000"))
GRAPH = "https://graph.facebook.com/v21.0"

SEEN_MESSAGE_IDS = deque(maxlen=5000)
_SEEN_SET = set()
_SEEN_LOCK = threading.Lock()
# Persistent-ish dedupe: message ids appended to a file so a
# process restart (same filesystem) still recognises webhook
# replays. A fresh deploy container may lose the file, so the
# stale-timestamp guard below is the cross-deploy protection.
SEEN_IDS_FILE = os.getenv(
    "SEEN_MESSAGE_IDS_FILE",
    os.path.join(tempfile.gettempdir(),
                 "tawzoon-whatsapp-seen-ids.txt"))
# Webhook replays after a deploy can re-deliver hours-old
# customer messages (live 15 Dec: 17:30 "আচ্ছা" answered
# 21:12, out of sequence). Anything older than this is
# ignored entirely: no reply, no context, no pause change.
STALE_MESSAGE_SECONDS_DEFAULT = 600


def stale_message_seconds():
    raw = (os.getenv("STALE_MESSAGE_SECONDS") or "").strip()
    if not raw:
        return STALE_MESSAGE_SECONDS_DEFAULT
    try:
        seconds = int(float(raw))
    except (TypeError, ValueError):
        return STALE_MESSAGE_SECONDS_DEFAULT
    if seconds <= 0:
        return STALE_MESSAGE_SECONDS_DEFAULT
    return min(seconds, 24 * 60 * 60)


def _load_seen_ids():
    try:
        with open(SEEN_IDS_FILE, encoding="utf-8") as fh:
            ids = [line.strip() for line in fh if line.strip()]
    except OSError:
        return
    for mid in ids[-5000:]:
        SEEN_MESSAGE_IDS.append(mid)
        _SEEN_SET.add(mid)


_load_seen_ids()


def _message_timestamp(message):
    try:
        ts = int(float((message or {}).get("timestamp")))
    except (TypeError, ValueError):
        return None
    return ts if ts > 0 else None


def _is_stale_message(message, now=None):
    """True only when a parseable timestamp is too old.

    Missing/unparseable timestamps are allowed through (some
    payloads omit them); a future timestamp (clock skew) is
    never stale."""
    ts = _message_timestamp(message)
    if ts is None:
        return False
    return (now or time.time()) - ts > stale_message_seconds()
HUMAN_PAUSED = {}  # wa_id -> expiry (team manual reply)
# Pause rule (Sha Ali 15 Dec): the handoff WORDING still says
# wait, someone will talk within 30 minutes — but automatic
# replies resume after 10 minutes in that chat. Same for a
# team manual reply: AI stays off while the team is talking
# and reconnects 10 minutes after the LAST manual reply
# (every manual echo resets that chat's timer). Per chat,
# every section (text/voice/picture); other chats continue.
AUTO_RESUME_PAUSE_SECONDS = 10 * 60  # default: 600s each
_MAX_PAUSE_SECONDS = 24 * 60 * 60  # typo guard: never lock a chat >1 day


def _pause_seconds(env_name):
    """Pause length from env (seconds), default 600.

    For a short live test set HANDOFF_PAUSE_SECONDS=30 (or 60)
    and/or MANUAL_PAUSE_SECONDS=30 in Railway Variables and
    restart/redeploy; afterwards remove them (or set 600) and
    restart again to restore 10 minutes. Read on every use, so
    the value always matches the process env. Empty, invalid,
    or <=0 falls back to 600 — a typo must never disable the
    pause or crash the bot."""
    raw = (os.getenv(env_name) or "").strip()
    if not raw:
        return AUTO_RESUME_PAUSE_SECONDS
    try:
        seconds = int(float(raw))
    except (TypeError, ValueError):
        return AUTO_RESUME_PAUSE_SECONDS
    if seconds <= 0:
        return AUTO_RESUME_PAUSE_SECONDS
    return min(seconds, _MAX_PAUSE_SECONDS)


def handoff_pause_seconds():
    return _pause_seconds("HANDOFF_PAUSE_SECONDS")


def manual_pause_seconds():
    return _pause_seconds("MANUAL_PAUSE_SECONDS")


# Import-time snapshot (env at process start); the functions
# above are what the pause timers actually use.
HANDOFF_PAUSE_SECONDS = handoff_pause_seconds()
MANUAL_PAUSE_SECONDS = manual_pause_seconds()
HUMAN_HANDOFF_PAUSED = {}  # wa_id -> expiry
NOTICE_REPLY_COUNTS = {}  # (sender, date) -> notice replies sent
ANNOYANCE_WINDOW_SECONDS = 600
ANNOYANCE_EVENTS = {}  # wa_id -> [(at, score)] strong annoyance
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
    mid = str(mid)
    with _SEEN_LOCK:
        if mid in _SEEN_SET:
            return True
        if len(SEEN_MESSAGE_IDS) == SEEN_MESSAGE_IDS.maxlen:
            _SEEN_SET.discard(SEEN_MESSAGE_IDS[0])
        SEEN_MESSAGE_IDS.append(mid)
        _SEEN_SET.add(mid)
        try:
            with open(SEEN_IDS_FILE, "a", encoding="utf-8") as fh:
                fh.write(mid + "\n")
        except OSError:
            pass  # dedupe file is best-effort, never crash
    return False


def _seen_before(mid):
    """Peek only: True if this webhook message id was already
    handled (Meta retry), without marking it seen."""
    if not mid:
        return False
    with _SEEN_LOCK:
        return str(mid) in _SEEN_SET



# --- WhatsApp username / BSUID identity ---
# Username customers may arrive with NO phone number:
# contacts[].wa_id and messages[].from are omitted, and the
# sender is identified by a business-scoped user ID (BSUID,
# e.g. "BD.13491208655302741918") in contacts[].user_id /
# messages[].from_user_id, plus profile.username. Replies to
# a BSUID go in the "recipient" field, never "to", and never
# to the @username itself. Canonical sender key prefers the
# phone when known; aliases keep context/title/pause on the
# same chat when the same person later appears with/without
# a number.
_IDENTITY_ALIASES = {}  # any id/username -> canonical sender
_RECIPIENTS = {}  # canonical sender -> phone or BSUID to send to
_BSUID_RE = re.compile(r"^[A-Za-z]{2}(?:\.ENT)?\.[A-Za-z0-9]{1,128}$")


def _is_bsuid(value):
    return bool(_BSUID_RE.match(str(value or "").strip()))


def _is_phone(value):
    return bool(re.fullmatch(r"\+?\d{7,15}", str(value or "").strip()))


def _migrate_sender_state(old, new):
    if not old or not new or old == new:
        return
    for name in ("HUMAN_PAUSED", "HUMAN_HANDOFF_PAUSED",
                 "ANNOYANCE_EVENTS", "RECENT_IMAGES",
                 "RECENT_CONTEXT", "TOPIC_MEMORY",
                 "RECENT_AVAILABILITY", "RECENT_PRODUCT_REPLIES",
                 "_ADDRESS_TURN", "_TITLE_LOCK", "VOICE_FAILS"):
        store = globals().get(name)
        if isinstance(store, dict) and old in store:
            store.setdefault(new, store.pop(old))
    if old in LINKS_SENT:
        LINKS_SENT.discard(old)
        LINKS_SENT.add(new)
    for key in [k for k in RECENT_TRIGGERS if k[0] == old]:
        RECENT_TRIGGERS.setdefault((new,) + key[1:],
                                   RECENT_TRIGGERS.pop(key))
    for alias, canonical in list(_IDENTITY_ALIASES.items()):
        if canonical == old:
            _IDENTITY_ALIASES[alias] = new
    if old in _RECIPIENTS:
        _RECIPIENTS.setdefault(new, _RECIPIENTS.pop(old))


def _canonical_sender(phone="", bsuid="", username=""):
    phone = str(phone or "").strip()
    bsuid = str(bsuid or "").strip()
    username = str(username or "").strip().lstrip("@").lower()
    if phone and not _is_phone(phone):
        # A name/username sitting in a number field is not a
        # recipient; treat it as the username instead.
        username = username or phone.lstrip("@").lower()
        phone = ""
    if bsuid and not _is_bsuid(bsuid):
        bsuid = ""
    known = [v for v in (phone, bsuid, username) if v]
    previous = next((_IDENTITY_ALIASES[v] for v in known
                     if v in _IDENTITY_ALIASES), "")
    canonical = phone or bsuid or previous or \
        (f"username:{username}" if username else "")
    if not canonical:
        return ""
    if previous and previous != canonical:
        _migrate_sender_state(previous, canonical)
    for value in known:
        _IDENTITY_ALIASES[value] = canonical
    recipient = phone or bsuid
    if recipient:
        # Phone wins when known; otherwise reply to the BSUID.
        if _is_phone(recipient) or canonical not in _RECIPIENTS:
            _RECIPIENTS[canonical] = recipient
    return canonical


def _resolve_sender(message, contact=None):
    message = message or {}
    raw_contact = contact
    contact = contact if isinstance(contact, dict) else {}
    profile = contact.get("profile") or {}
    phone = message.get("from") or contact.get("wa_id") or ""
    if not phone and isinstance(raw_contact, str):
        phone = raw_contact
    bsuid = (message.get("from_user_id") or contact.get("user_id")
             or contact.get("parent_user_id") or "")
    username = (message.get("username") or profile.get("username")
                or contact.get("username") or "")
    return _canonical_sender(phone, bsuid, username)


def _sender_recipient(sender):
    return _RECIPIENTS.get(sender) or \
        (sender if _is_phone(sender) or _is_bsuid(sender) else "")

@app.route("/", methods=["GET"])
def home():
    return "TawZoon WhatsApp Bot is running!", 200


# --- WhatsApp account approval (owner order 16 Dec 2026) ---
# Site POSTs /notify-registration (shared secret) on new reseller
# register -> bot messages owner. Owner replies just "accept" or
# "approve" (approves most recent pending) or "accept <phone>"
# -> bot approves via site internal API -> welcome to reseller.
OWNER_WHATSAPP = os.getenv("OWNER_WHATSAPP", "8801722439516")
# Pending registrations notified to owner, oldest first. Plain
# "ok"/"accept"/"approve" approves the most recent (last) one;
# "ok 01XXXXXXXXX" approves that exact account even after a
# bot restart/redeploy lost the pending list.
_PENDING_REGISTRATIONS = []
_PENDING_WELCOME = {}
_PENDING_FILE = os.getenv(
    "PENDING_REGISTRATIONS_FILE",
    os.path.join(tempfile.gettempdir(),
                 "tawzoon-whatsapp-pending-registrations.json"))
APPROVAL_SECRET = os.getenv("APPROVAL_SECRET", "")
SITE_API_URL = os.getenv(
    "SITE_API_URL", "https://tawzoon.ai.studio").rstrip("/")
# Live site moved to tawzoon.ai.studio (19 Dec 2026). An old
# Railway SITE_API_URL pointing at the backup domain would
# approve on the wrong site / fail, so normalise that exact
# old host to the live one. Any other explicit URL is kept.
if SITE_API_URL in ("https://tawzoon-app-backup.ai.studio",
                    "http://tawzoon-app-backup.ai.studio"):
    SITE_API_URL = "https://tawzoon.ai.studio"
# Any backup-domain link inside a site payload is rewritten to
# the live domain before it reaches WhatsApp (20 Dec tests:
# order/reseller/withdraw/topup links all showed backup).
def _live_link(text):
    return str(text or "").replace(
        "https://tawzoon-app-backup.ai.studio",
        "https://tawzoon.ai.studio").replace(
        "http://tawzoon-app-backup.ai.studio",
        "https://tawzoon.ai.studio")


def _dhaka_now():
    import datetime as _dt
    return _dt.datetime.now(
        _dt.timezone(_dt.timedelta(hours=6))).strftime(
            "%d-%m-%Y %I:%M %p")


def _num(value, default=0):
    try:
        return float(str(value).replace(",", "").replace("৳", ""))
    except (TypeError, ValueError):
        return float(default)


def _money(value):
    n = _num(value)
    return str(int(n)) if n == int(n) else f"{n:.2f}"


def _save_pending_registrations():
    try:
        with open(_PENDING_FILE, "w", encoding="utf-8") as fh:
            json.dump(_PENDING_REGISTRATIONS, fh)
    except OSError:
        pass  # best-effort; "ok <phone>" still works without it


def _load_pending_registrations():
    try:
        with open(_PENDING_FILE, encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return
    for row in rows if isinstance(rows, list) else []:
        phone = re.sub(r"\D", "", str((row or {}).get("phone") or ""))
        if len(phone) == 11 and phone.startswith("01"):
            _PENDING_REGISTRATIONS.append(
                {"name": str(row.get("name") or ""), "phone": phone})


_load_pending_registrations()
CHANNEL_LINK = "https://whatsapp.com/channel/0029Vb9dGzLFSAtAPMl13C2C"


def _approval_secret_ok(req):
    return bool(APPROVAL_SECRET) and hmac.compare_digest(
        req.headers.get("x-tawzoon-secret", ""), APPROVAL_SECRET)


@app.route("/notify-registration", methods=["POST"])
def notify_registration():
    if not _approval_secret_ok(request):
        return "Forbidden", 403
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    district = str(data.get("district") or "").strip()
    thana = str(data.get("thana") or "").strip()
    email = str(data.get("email") or "").strip()
    reference = str(data.get("reference") or "").strip()
    referral_owner = str(data.get("referralOwnerName") or "").strip()
    if not name or len(phone) != 11:
        return "Bad request", 400
    _PENDING_REGISTRATIONS[:] = [
        p for p in _PENDING_REGISTRATIONS if p["phone"] != phone]
    _PENDING_REGISTRATIONS.append({"name": name, "phone": phone})
    _save_pending_registrations()
    # Reference line: show whoever/code they came through. Official
    # code, a reseller's name + code, an unknown code, or direct.
    if reference.upper() == "TAWZOON9516" or "অফিসিয়াল" in referral_owner \
            or "অফিসিয়াল" in referral_owner:
        ref_text = "অফিসিয়াল (TAWZOON9516)"
    elif reference and referral_owner and "সাধারণ" not in referral_owner \
            and "কোড ছাড়া" not in referral_owner \
            and "কোড ছাড়া" not in referral_owner:
        ref_text = f"{referral_owner} ({reference})"
    elif reference:
        ref_text = reference
    elif referral_owner and "সাধারণ" not in referral_owner \
            and "কোড ছাড়া" not in referral_owner \
            and "কোড ছাড়া" not in referral_owner:
        ref_text = referral_owner
    else:
        ref_text = "অফিসিয়াল/সরাসরি"
    ok = send_message(OWNER_WHATSAPP,
        "🆕 নতুন রিসেলার অ্যাকাউন্ট খুলছে!\n"
        f"নাম: *{name}*\n"
        f"মোবাইল: {phone}\n"
        + (f"ইমেইল: {email}\n" if email else "")
        + f"জেলা: *{district or '—'}*\n"
        f"থানা: *{thana or '—'}*\n"
        f"রেফারেন্স: *{ref_text}*\n"
        f"সময়: {_dhaka_now()} (ঢাকা)\n"
        f"অ্যাডমিনে রিসেলার দেখুন: {SITE_API_URL}/r/{phone}\n\n"
        "অনুমোদন করতে নম্বরসহ লিখুন:\n"
        f"accept {phone}\n"
        "(শুধু ok লিখলেও সবশেষেরটাই অনুমোদন হবে)")
    return ("OK" if ok else "Send failed"), (200 if ok else 502)


@app.route("/notify-order", methods=["POST"])
def notify_order():
    if not _approval_secret_ok(request):
        return "Forbidden", 403
    d = request.get_json(silent=True) or {}
    items = d.get("items") or d.get("products") or []
    if isinstance(items, dict):
        items = list(items.values())
    # Recompute from items: site payload totals were wrong in
    # 20 Dec tests (delivery 0, total of 1 item only).
    items_total = sum(_num(it.get("quantity") or 1) *
                      _num(it.get("unitPrice") or it.get("price") or 0)
                      for it in items if isinstance(it, dict))
    products_total = _num(d.get("productsTotal") or d.get("productTotal"))
    if items_total and abs(items_total - products_total) > 0.5:
        products_total = items_total
    delivery = _num(d.get("deliveryCharge") or d.get("delivery"))
    grand = _num(d.get("grandTotal") or d.get("total"))
    if products_total and grand > products_total and not delivery:
        delivery = grand - products_total
    if products_total and delivery:
        grand = products_total + delivery
    elif not grand:
        grand = products_total + delivery
    due = _num(d.get("dueAmount") or d.get("due"), grand)
    _advance = _num(d.get("advancePaid") or d.get("advance") or
                    d.get("paidAmount"))
    if not due or (abs(due - (grand - _advance)) > 0.5):
        due = grand - _advance
    addr = str(d.get('customerAddress') or d.get('address') or '')
    district = str(d.get('district') or d.get('customerDistrict') or '')
    thana = str(d.get('thana') or d.get('customerThana') or '')
    m = re.match(r'জেলা:\s*(.*?),\s*থানা:\s*(.*?),\s*ঠিকানা:\s*(.*)', addr)
    if m:
        district = district or m.group(1)
        thana = thana or m.group(2)
        addr = m.group(3)
    addr_lines = []
    if district:
        addr_lines.append(f"জেলা: *{district}*")
    if thana:
        addr_lines.append(f"থানা: *{thana}*")
    if addr:
        addr_lines.append(f"ঠিকানা: {addr}")
    note = str(d.get('note') or d.get('notes') or
               d.get('customerNote') or '').strip()
    lines = ["*🛒 নতুন অর্ডার আসছে!*", "",
             f"*অর্ডার কোড: {d.get('orderCode') or ''}*",
             f"অ্যাডমিনে অর্ডার দেখুন: {SITE_API_URL}/o/{d.get('orderCode') or ''}",
             f"সময়: {_dhaka_now()} (ঢাকা)",
             f"রিসেলার: *{d.get('employeeName') or ''}*\nরিসেলার নম্বর: {d.get('employeePhone') or ''}", "",
             "ক্রেতা:",
             f"```{d.get('customerName') or ''}```",
             f"```{d.get('customerPhone') or ''}```"] + addr_lines + ["",
             f"পণ্য: {len(items)} টা"]
    for it in items:
        if not isinstance(it, dict):
            continue
        qty = _num(it.get('quantity') or 1)
        price = _num(it.get('unitPrice') or it.get('price') or 0)
        lines.append(f"• {it.get('productName') or it.get('name') or 'পণ্য'} ({it.get('productCode') or it.get('sku') or ''}) "
                     f"সাইজ: {it.get('size') or '-'} × {_money(qty)} = ৳{_money(qty*price)}")
    lines += ["", f"পণ্যের মোট: ৳{_money(products_total)}",
              f"ডেলিভারি চার্জ: ৳{_money(delivery)}",
              f"*সর্বমোট: ৳{_money(grand)}*",
              f"বাকি: ৳{_money(due)} ({d.get('paymentMethod') or 'COD'})"]
    if note:
        lines.append(f"নোট: {note}")
    ok = send_message(OWNER_WHATSAPP, _live_link("\n".join(lines)))
    if ok:
        print(f"[notify-order] free-form sent for {d.get('orderCode') or ''}")
        for it in items:
            if not isinstance(it, dict):
                continue
            img = _live_link(str(it.get("imageUrl") or it.get("image") or ""))
            if img.startswith("/"):
                img = SITE_API_URL + img
            if img.startswith("http"):
                send_image_url(OWNER_WHATSAPP, img,
                               f"{it.get('productName') or it.get('name') or 'পণ্য'} ({it.get('productCode') or it.get('sku') or ''})")
        return "OK", 200
    print(f"[notify-order] free-form FAILED for {d.get('orderCode') or ''}; "
          "trying template tawzoon_order_alert")
    total_text = (f"সর্বমোট ৳{_money(grand)}, বাকি ৳{_money(due)} "
                  f"({d.get('paymentMethod') or 'COD'})")
    admin_link = f"{SITE_API_URL}/o/{d.get('orderCode') or ''}"
    tok = send_template(OWNER_WHATSAPP, "tawzoon_order_alert", "bn",
                        [d.get('orderCode') or '', total_text, admin_link])
    if tok:
        return "OK (template fallback)", 200
    return "Send failed (free-form and template)", 502

@app.route("/notify-money", methods=["POST"])
def notify_money():
    if not _approval_secret_ok(request):
        return "Forbidden", 403
    d = request.get_json(silent=True) or {}
    img = _live_link(str(d.get("screenshotUrl") or d.get("screenshot") or ""))
    if img.startswith("/"):
        img = SITE_API_URL + img
    fields = dict(d.get("fields") or {})
    _rid = str(d.get("requestId") or d.get("id") or "").strip()
    _rtype = str(d.get("requestType") or d.get("type") or "").strip()
    # Fill gaps site payload left out in 20 Dec tests.
    def _pick(*keys):
        for k in keys:
            if d.get(k) not in (None, ""):
                return d.get(k)
            if fields.get(k) not in (None, ""):
                return fields.get(k)
        return ""
    amount = _pick("amount", "Amount", "পরিমাণ")
    fee = _pick("fee", "Fee", "charge", "চার্জ")
    net = _pick("netAmount", "net", "netPayable", "Net", "নেট")
    if amount != "" and fee != "" and net == "":
        net = _money(_num(amount) - _num(fee))
    extra = []
    if _rid:
        extra.append(f"রিকোয়েস্ট আইডি: {_rid}")
    extra.append(f"অবস্থা: {_pick('status','Status') or 'পেন্ডিং'}")
    _mtype = _pick("transactionType", "accountType", "typeLabel",
                   "methodType", "ধরন")
    if _mtype and _mtype not in (_rtype,):
        extra.append(f"ধরন: {_mtype}")
    if fee != "":
        extra.append(f"চার্জ: ৳{_money(fee)}")
    if net != "":
        extra.append(f"নেট পাবেন: ৳{_money(net)}")
    _note = _pick("note", "notes", "নোট")
    if _note:
        extra.append(f"নোট: {_note}")
    if _rtype in ("load", "topup"):
        extra.append("স্ক্রিনশট: " + ("আছে" if img.startswith("http")
                                      else "নাই ⚠️"))
    _is_load = _rtype in ("load", "topup")
    title = "💰 টাকা লোড" if _is_load else "💸 টাকা উত্তোলন"
    _rname = _pick("resellerName", "name", "Reseller", "রিসেলার")
    _rphone = _pick("resellerPhone", "phone", "mobile", "নম্বর")
    _method = _pick("method", "Method", "মেথড")
    _account = _pick("account", "accountNumber", "sender", "অ্যাকাউন্ট")
    _trxid = _pick("trxId", "transactionId", "TrxID")
    lines = [title]
    if _rname or _rphone:
        lines.append(f"রিসেলার: {_rname} ({_rphone})".strip())
    if amount != "":
        lines.append(f"পরিমাণ: ৳{_money(amount)}")
    if fee != "":
        lines.append(f"ফি: ৳{_money(fee)}")
    if net != "":
        lines.append(f"নেট পাবেন: ৳{_money(net)}")
    if _method or _mtype:
        lines.append(f"মেথড: {_method} {_mtype}".strip())
    if _account:
        lines.append(f"অ্যাকাউন্ট: {_account}")
    if _trxid:
        lines.append(f"TrxID: {_trxid}")
    if _note:
        lines.append(f"নোট: {_note}")
    if _rid and _rtype in ("load", "topup", "withdraw"):
        _short = "l" if _rtype in ("load", "topup") else "w"
        lines.append(f"অ্যাডমিনে দেখুন: {SITE_API_URL}/{_short}/{_rid}")
    ok = send_message(OWNER_WHATSAPP, _live_link("\n".join(lines)))
    if img.startswith("http"):
        send_image_url(OWNER_WHATSAPP, img, "স্ক্রিনশট")
    return ("OK" if ok else "Send failed"), (200 if ok else 502)

def _handle_owner_accept(sender, text):
    """True if this was an owner accept command (handled)."""
    digits = re.sub(r"\D", "", str(sender or ""))
    if digits != OWNER_WHATSAPP:
        return False
    m = re.fullmatch(
        r"(?:accept|approve|ok|okay)"
        r"(?:\s+(?:koro|korun|করো|করুন))?"
        r"(?:\s+(\+?8801\d{9}|01\d{9}))?[.!।]*",
        (text or "").strip(), re.IGNORECASE)
    if not m:
        return False
    if m.group(1):
        _digits = re.sub(r"\D", "", m.group(1))
        phone = "0" + _digits[3:] if _digits.startswith("880") else _digits
    elif _PENDING_REGISTRATIONS:
        phone = _PENDING_REGISTRATIONS[-1]["phone"]
    else:
        send_message(OWNER_WHATSAPP,
            "Bot-এর কাছে এখন কোনো pending reseller-এর তালিকা নাই "
            "(restart হলে তালিকা হারাতে পারে)। নির্দিষ্ট account "
            "approve করতে নম্বরসহ লিখুন, যেমন: ok 01XXXXXXXXX")
        return True
    if not APPROVAL_SECRET:
        send_message(OWNER_WHATSAPP,
            f"⚠️ {phone} approve হয় নাই। Bot-এর APPROVAL_SECRET "
            "setting নাই, তাই site-কে বলা যাচ্ছে না।")
        return True
    try:
        r = requests.post(
            SITE_API_URL + "/api/internal/approve-employee",
            json={"phone": phone},
            headers={"x-tawzoon-secret": APPROVAL_SECRET},
            timeout=20)
        data = r.json() if r.headers.get(
            "content-type", "").startswith("application/json") else {}
    except Exception as e:
        print(f"Approve API error: {e}", flush=True)
        data, r = {}, None
    if not data.get("success"):
        send_message(OWNER_WHATSAPP,
            f"⚠️ {phone} approve হয় নাই। "
            f"{data.get('error') or 'Site API error, আবার try করুন।'}")
        return True
    _PENDING_REGISTRATIONS[:] = [
        p for p in _PENDING_REGISTRATIONS if p["phone"] != phone]
    _save_pending_registrations()
    name = data.get("name") or ""
    if data.get("alreadyApproved"):
        send_message(OWNER_WHATSAPP,
            f"✅ {name} ({phone}) আগেই approve করা আছে।")
        return True
    _welcome_ok = send_template("880" + phone[1:], "tawzoon_welcome", "bn", [name or "ভাই"])
    if not _welcome_ok:
        _welcome_ok = send_message("880" + phone[1:],
            f"আসসালামু আলাইকুম {name}। স্বাগতম TawZoon-এ! 🎉\n"
            "আপনার reseller account accept হয়েছে। এখন থেকে সুন্দরভাবে "
            "কাজ করতে পারবেন।\n\n"
            "Apps download করছেন কিনা অবশ্যই আমাদেরকে জানাবেন।\n"
            "Download: https://tawzoon.ai.studio/download\n"
            "Website: https://tawzoon.ai.studio/\n\n"
            "আমাদের channel/group-এ add হয়ে থাকেন, product marketing-এর "
            f"জন্য এখানে product দেওয়া হয়:\n{CHANNEL_LINK}")
    if _welcome_ok and isinstance(_welcome_ok, str):
        _PENDING_WELCOME[_welcome_ok] = {"name": name, "phone": phone}
        send_message(OWNER_WHATSAPP,
            f"✅ {name} ({phone}) approve হইছে। Welcome পাঠানো হইছে, পৌঁছাইলে আবার জানাচ্ছি।")
    elif _welcome_ok:
        send_message(OWNER_WHATSAPP,
            f"✅ {name} ({phone}) approve হইছে। Welcome পাঠানো হইছে, পৌঁছাইছে কিনা নিশ্চিত না।")
    else:
        send_message(OWNER_WHATSAPP,
            f"✅ {name} ({phone}) approve হইছে, কিন্তু welcome message যায় নাই। নম্বরে WhatsApp নাই বা Meta নেয় নাই।")
    return True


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
    # Team replied manually in WhatsApp Business app -> AI off
    # in that chat until 10 min after the LAST manual reply;
    # each new manual echo resets the timer.
    if field in ("smb_message_echoes", "message_echoes"):
        echoes = value.get("message_echoes") or value.get("messages") or []
        for echo in echoes:
            if already_seen(echo.get("id")):
                continue
            if _is_stale_message(echo):
                # Replayed old manual echo: its pause window
                # is long over; never pause the chat now.
                print("Stale manual echo ignored.", flush=True)
                continue
            rid = _canonical_sender(
                echo.get("to") or echo.get("recipient_id") or "",
                echo.get("recipient_user_id")
                or echo.get("to_user_id") or echo.get("user_id") or "",
                echo.get("username")
                or echo.get("recipient_username") or "")
            if rid and _sender_recipient(rid):
                _echo_ts = _message_timestamp(echo) or time.time()
                HUMAN_PAUSED[str(rid)] = \
                    _echo_ts + manual_pause_seconds()
                _remember(str(rid),"business",extract_text(echo) or "[product photo]")
                if echo.get("type")=="image":
                    RECENT_IMAGES[str(rid)]={"bytes":None,"mime":None,
                        "media_id":(echo.get("image") or {}).get("id"),
                        "caption":extract_text(echo),"at":time.time(),
                        "answered_at":0,"owner_sent":True}
                print("Team took over chat — AI off there until "
                      f"{manual_pause_seconds()}s after last "
                      "manual reply.")
        return
    if field == "messages" and value.get("statuses"):
        for st in value.get("statuses") or []:
            print(f"WA status id={st.get('id')} status={st.get('status')} "
                  f"recipient={st.get('recipient_id')} errors={st.get('errors')}", flush=True)
            pend = _PENDING_WELCOME.get(st.get("id"))
            if not pend:
                continue
            if st.get("status") in ("delivered", "read"):
                _PENDING_WELCOME.pop(st.get("id"), None)
                send_message(OWNER_WHATSAPP,
                    f"✅ {pend['name']} ({pend['phone']}) welcome message পৌঁছাইছে।")
            elif st.get("status") == "failed":
                _PENDING_WELCOME.pop(st.get("id"), None)
                errs = st.get("errors") or [{}]
                why = errs[0].get("title") or errs[0].get("message") or "Meta delivery failed"
                send_message(OWNER_WHATSAPP,
                    f"⚠️ {pend['name']} ({pend['phone']}) approve হইছে, কিন্তু welcome message পৌঁছায় নাই। কারণ: {why}")
        if not value.get("messages"):
            return
    if field != "messages":
        return  # history sync, app state: ignore
    contacts = value.get("contacts") or []
    for message in value.get("messages") or []:
        contact = _match_contact(message, contacts)
        handle_message(message,
                       (contact.get("profile") or {}).get("name", ""),
                       contact)


def _match_contact(message, contacts):
    ids = {str(message.get(k)) for k in
           ("from", "from_user_id", "username") if message.get(k)}
    for contact in contacts:
        profile = contact.get("profile") or {}
        theirs = {str(contact.get(k)) for k in
                  ("wa_id", "user_id", "parent_user_id", "username")
                  if contact.get(k)}
        if profile.get("username"):
            theirs.add(str(profile["username"]))
        if ids & theirs:
            return contact
    return contacts[0] if len(contacts) == 1 else {}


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


# --- Human handoff: wording 30 min, auto-resume 10 min ---
# Sha Ali 15 Dec 18:20: customer says bot/automation er sathe
# kotha bolte chai na, human/admin/manush er sathe kotha chai,
# or is excessively annoyed -> one short human reply, automatic
# off in that chat 10 minutes, then auto-resume. Other chats
# continue. A single "faltu" is NOT enough (normal sorry reply).
_BOT_WORDS = ("bot", "automation", "automatic", "robot", "ai",
              "বট", "অটোমেশন", "অটোমেটিক", "রোবট", "এআই")
_BOT_REFUSAL = ("chai na", "chao na", "bolbo na", "bolte chai na",
                "kotha bolbo na", "kotha chai na", "bondho", "off",
                "tham", "stop", "dio na", "চাই না", "বলবো না",
                "বলতে চাই না", "কথা বলবো না", "বন্ধ", "থাম",
                "দিও না", "না")
_HUMAN_WORDS = ("human", "admin", "manush", "manusher", "agent",
                "representative", "malik", "owner", "মানুষ",
                "মানুষের", "অ্যাডমিন", "এডমিন", "মালিক", "প্রতিনিধি")
_STOP_WORDS = ("bondho", "off", "tham", "stop", "ar na", "dio na",
               "reply na", "message na", "বন্ধ", "থাম", "আর না",
               "দিও না", "রিপ্লাই না", "মেসেজ না")
_STRONG_ANNOYANCE = (
    "birokto", "biroktikor", "বিরক্ত", "বিরক্তিকর",
    "khub faltu", "ekdom faltu", "onek faltu", "khub baje",
    "ekdom baje", "onek baje", "khub kharap", "ekdom kharap",
    "faltu service", "baje service", "service faltu",
    "service baje", "ফালতু সার্ভিস", "বাজে সার্ভিস",
    "খুব ফালতু", "একদম ফালতু", "খুব বাজে", "একদম বাজে",
    "খুব খারাপ", "একদম খারাপ", "sojjo hocche na",
    "সহ্য হচ্ছে না", "matha kharap", "মাথা খারাপ")
_MEDIUM_ANNOYANCE = ("faltu", "baje", "kharap", "ফালতু", "বাজে",
                     "খারাপ", "useless", "rubbish")


def _handoff_norm(text):
    return " ".join(re.sub(r"[^\w\u0980-\u09ff ]", " ",
                           (text or "").lower()).split())


def _phrase_in(t, phrases):
    """Whole-phrase match: "ai" must not fire inside "bhai/chai",
    "off" must not fire inside "office", "na" not inside words."""
    return any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", t)
               for p in phrases)


def _explicit_human_handoff(text):
    """Customer explicitly refuses bot/automation or asks for a
    human/admin/manush. Bangla + Banglish, voice transcript too
    (same text path)."""
    t = _handoff_norm(text)
    if not t:
        return False
    # "bot/automation/ai er sathe kotha bolte chai na" etc.
    _bot = re.search(
        r"(?<!\w)(bot|automation|automatic|robot|ai)(er|ta|tar)?(?!\w)"
        r"|(বট|অটোমেশন|অটোমেটিক|রোবট|এআই)(ের|টা|টার)?", t)
    if _bot and _phrase_in(t, _BOT_REFUSAL):
        return True
    # "human/admin/manush er sathe kotha bolbo/chai"
    if _phrase_in(t, _HUMAN_WORDS) and _phrase_in(t, (
            "sathe kotha", "সাথে কথা", "sathe bolbo", "সাথে বলব",
            "sathe bolte", "সাথে বলতে")):
        return True
    # "admin chai / human lagbe / manush den" (not admin panel)
    if not _phrase_in(t, ("panel", "page", "dashboard", "link",
                          "প্যানেল", "পেজ", "ড্যাশবোর্ড", "লিংক")) and \
            any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)"
                          rf"[^.?!]{{0,20}}(?<!\w)"
                          rf"(chai|lagbe|den|din|চাই|লাগবে|দেন|দিন)(?!\w)", t)
                for w in _HUMAN_WORDS):
        return True
    if _phrase_in(t, (
            "karo sathe kotha", "কারো সাথে কথা", "real person",
            "asol manush", "আসল মানুষ", "customer care",
            "কাস্টমার কেয়ার", "support team", "সাপোর্ট টিম",
            "shorasori kotha", "সরাসরি কথা",
            "reply bondho", "রিপ্লাই বন্ধ", "automatic bondho",
            "ar reply dio na", "আর রিপ্লাই দিও না",
            "ar message dio na", "আর মেসেজ দিও না")):
        return True
    return False


def _annoyance_score(text):
    """2 = strong (birokto / khub-ekdom faltu-baje / faltu
    service), 1 = medium (single faltu/baje), 0 = none."""
    t = _handoff_norm(text)
    if any(w in t for w in _STRONG_ANNOYANCE):
        return 2
    if any(w in t for w in _MEDIUM_ANNOYANCE):
        return 1
    return 0


def _handoff_trigger(sender, text, now=None):
    """'explicit' / 'annoyed' / None. Excessive annoyance =
    strong + stop in one message, or repeated annoyance
    scoring >=4 within 10 minutes (2 strong, or e.g. faltu +
    faltu service + faltu). One faltu/baje service alone
    never pauses."""
    now = time.time() if now is None else now
    if _explicit_human_handoff(text):
        return "explicit"
    score = _annoyance_score(text)
    if not score:
        return None
    t = _handoff_norm(text)
    if score >= 2 and _phrase_in(t, _STOP_WORDS):
        return "annoyed"
    events = [(at, s) for at, s in ANNOYANCE_EVENTS.get(sender, [])
              if now - at <= ANNOYANCE_WINDOW_SECONDS]
    events.append((now, score))
    ANNOYANCE_EVENTS[sender] = events
    if sum(s for _, s in events) >= 4:
        return "annoyed"
    return None


def _start_human_handoff(sender, reason, now=None):
    now = time.time() if now is None else now
    HUMAN_HANDOFF_PAUSED[sender] = now + handoff_pause_seconds()
    ANNOYANCE_EVENTS.pop(sender, None)
    print(f"Human handoff ({reason}) — wording says 30 min, "
          f"automatic replies resume after "
          f"{handoff_pause_seconds()}s in this chat.",
          flush=True)
    if reason == "annoyed":
        return ("দুঃখিত, বিরক্ত করে ফেললাম। ঠিক আছে, আপনি "
                "অপেক্ষা করুন। ৩০ মিনিটের মধ্যে কেউ এসে "
                "আপনার সাথে কথা বলবে।")
    return ("ঠিক আছে, আপনি অপেক্ষা করুন। ৩০ মিনিটের মধ্যে "
            "কেউ এসে আপনার সাথে কথা বলবে।")


def _human_handoff_paused(sender, now=None):
    now = time.time() if now is None else now
    expiry = HUMAN_HANDOFF_PAUSED.get(sender, 0)
    if expiry > now:
        return expiry
    if expiry:
        HUMAN_HANDOFF_PAUSED.pop(sender, None)  # auto-resume
    return 0


def _manual_paused(sender, now=None):
    """Team manual chat: AI off until 10 min after the last
    manual reply in THIS chat, then auto-reconnects."""
    now = time.time() if now is None else now
    expiry = HUMAN_PAUSED.get(sender, 0)
    if expiry > now:
        return expiry
    if expiry:
        HUMAN_PAUSED.pop(sender, None)  # auto-reconnect
    return 0


def handle_message(message, profile_name="", contact_wa_id=None):
    sender = _resolve_sender(message, contact_wa_id)
    if sender and not _sender_recipient(sender):
        # Username only, no phone/BSUID: Meta has no way to
        # send to an @username, so no reply is possible.
        already_seen(message.get("id"))
        print("Username-only sender, no recipient id — "
              "cannot reply.", flush=True)
        return
    if _is_stale_message(message):
        already_seen(message.get("id"))
        print("Stale message ignored — no out-of-sequence "
              "reply.", flush=True)
        return
    # Owner order 19 Dec 2026: customer replies stay OFF while
    # BOT_PAUSED, but the owner's own WhatsApp "ok"/accept for a
    # new reseller account must still work.
    if _seen_before(message.get("id")):
        print("Duplicate webhook ignored — owner ok must not "
              "approve a second account.", flush=True)
        return
    if _handle_owner_accept(sender, extract_text(message)):
        already_seen(message.get("id"))
        return
    if os.environ.get("BOT_PAUSED", "").strip().lower() in ("1", "true", "yes"):
        already_seen(message.get("id"))
        print("BOT_PAUSED: automatic replies stopped by owner order.", flush=True)
        return
    if os.environ.get("NOTICE_MODE", "").strip().lower() in ("1", "true", "yes"):
        # Owner order 16 Dec 2026: notice-only mode. Max 2 replies
        # per chat today, then no reply. Old bot logic stays below,
        # untouched; turn NOTICE_MODE off to restore it.
        import datetime as _dt
        _today = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=6))).strftime("%Y-%m-%d")
        _key = (sender, _today)
        _count = NOTICE_REPLY_COUNTS.get(_key, 0)
        already_seen(message.get("id"))
        if _count >= 2:
            print("NOTICE_MODE: 2 replies already sent today, no reply.", flush=True)
            return
        NOTICE_REPLY_COUNTS[_key] = _count + 1
        send_message(_sender_recipient(sender),
            "দুঃখিত, আমাদের website-এ technical সমস্যার কারণে server "
            "কিছুক্ষণের জন্য down আছে। আপনি আমাদের এই channel-এ add "
            "হয়ে থাকেন, পরবর্তী নোটিশ এখানেই জানিয়ে দেওয়া হবে: "
            "https://whatsapp.com/channel/0029Vb9dGzLFSAtAPMl13C2C")
        print(f"NOTICE_MODE: notice reply {_count + 1}/2 sent.", flush=True)
        return
    # Handoff pause gates EVERYTHING in this chat (text, voice,
    # product picture, follow-up) before any registration/wait,
    # so nothing automatic is sent or claimed while paused.
    _expiry = _human_handoff_paused(sender)
    if _expiry:
        already_seen(message.get("id"))
        print("Human handoff pause — no automatic reply "
              f"({int(_expiry - time.time())}s left).", flush=True)
        _remember(sender, "customer",
                  extract_text(message) or
                  f"[{message.get('type') or 'message'}]")
        return
    # Team manual pause gates EVERYTHING in this chat too
    # (text, voice, picture) until 10 min after the last
    # manual reply; a customer message never extends it.
    _m_expiry = _manual_paused(sender)
    if _m_expiry:
        already_seen(message.get("id"))
        print("Team manual chat — AI off "
              f"({int(_m_expiry - time.time())}s left).", flush=True)
        _remember(sender, "customer",
                  extract_text(message) or
                  f"[{message.get('type') or 'message'}]")
        return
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
    sender = _resolve_sender(message, contact_wa_id)
    if not sender or not _sender_recipient(sender) \
            or already_seen(message.get("id")):
        print("Duplicate/no sender — skip.", flush=True)
        return
    if _human_handoff_paused(sender):
        print("Human handoff pause — no automatic reply.",
              flush=True)
        return
    if _manual_paused(sender):
        print("Team manual chat — AI off until 10 min after "
              "last manual reply.", flush=True)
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
    # Human handoff (text / voice transcript / picture caption):
    # one short reply (wording 30 min), automatic resumes
    # after 10 min in this chat.
    if text:
        _reason = _handoff_trigger(sender, text)
        if _reason:
            _ctx = _context_text(sender)
            _remember(sender, "customer", text)
            mark_read_typing(message.get("id"))
            _reply = _start_human_handoff(sender, _reason)
            _final = add_respect(_reply, profile_name,
                                 sender=sender, context=_ctx,
                                 customer_text=text)
            _final = re.sub(r"01337176925", "", _final)
            send_message(sender, _final)
            _remember(sender, "business", _final)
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
            "মেসেজটা পেয়েছি, একটু চেক করে জানাচ্ছি।", profile_name, sender=sender,
            context=_context_text(sender), customer_text=text))
        return

    mark_read_typing(message.get("id"))
    # No picture yet: conversational AI asks for picture/name/
    # code first (home link appended by code) — no saved line.
    print("Building reply...", flush=True)
    _ctx = _context_text(sender)
    _remember(sender,"customer",text or "[product photo]")
    reply = build_reply(text, has_image=is_image, image_bytes=image_bytes,
                        image_mime=image_mime, context=_ctx)
    intent = detect_intent(text, has_image=is_image)
    # Section/product/profile replies keep only their own correct
    # link — never append work links to them.
    if "tawzoon.ai.studio/download" in reply:
        LINKS_SENT.add(sender)

    reply = _apply_overrides(text, reply, _ctx)

    if is_image and sender in RECENT_IMAGES:
        RECENT_IMAGES[sender]["answered_at"] = time.time()
    if intent == "human_handoff":
        # Fallback (detector above normally catches this first):
        # human handoff pauses automatic replies 10 minutes in
        # this chat only; other chats keep replying.
        HUMAN_HANDOFF_PAUSED[sender] = \
            time.time() + handoff_pause_seconds()
    print("Sending reply...", flush=True)
    reply=re.sub(r"01337176925","",reply)
    if reply.startswith("ওয়ালাইকুমুস সালাম") or "whatsapp.com/channel" in reply:
        # Salam wording stays exact, but the locked title
        # still applies — never flip স্যার/ম্যাম here.
        final = _apply_locked_title(reply, profile_name,
                                    sender=sender, context=_ctx,
                                    customer_text=text)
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
_TITLE_LOCK = {}  # sender -> "স্যার"/"ম্যাম" locked for the chat


_MADAM_CORRECTION = (
    "madam bolen", "madam bolben", "madam bole dakben",
    "madam dakben", "amake madam", "ami madam", "ami to madam",
    "ma'am bolen", "ma'am bolben", "mam bolen", "ম্যাম বলেন",
    "ম্যাম বলবেন", "ম্যাম বলে ডাকবেন", "ম্যাম ডাকবেন",
    "আমাকে ম্যাম", "আমি ম্যাডাম", "ami meye", "আমি মেয়ে",
    "ami mohila", "আমি মহিলা", "apu bolen", "আপু বলেন",
    "sir na madam", "স্যার না ম্যাম", "madam hobe", "ম্যাম হবে")
_SIR_CORRECTION = (
    "sir bolen", "sir bolben", "sir bole dakben", "sir dakben",
    "amake sir", "ami sir", "ami to sir", "স্যার বলেন",
    "স্যার বলবেন", "স্যার বলে ডাকবেন", "স্যার ডাকবেন",
    "আমাকে স্যার", "ami chele", "আমি ছেলে", "ami purush",
    "আমি পুরুষ", "bhaiya bolen", "ভাইয়া বলেন", "madam na sir",
    "ম্যাম না স্যার", "sir hobe", "স্যার হবে")


def _title_correction(text):
    """Title the customer asked for in THIS text, else "".
    Latest marker wins when both appear."""
    low = (text or "").lower()
    best, title = -1, ""
    for markers, want in ((_MADAM_CORRECTION, "ম্যাম"),
                          (_SIR_CORRECTION, "স্যার")):
        for m in markers:
            pos = low.rfind(m)
            if pos > best:
                best, title = pos, want
    return title


def _locked_title(name, sender=None, context="", customer_text=""):
    """One title per sender, locked for the chat: an explicit
    correction in the CURRENT message re-locks it; after that
    the lock persists — old context lines or a later sir/ম্যাম
    inside an AI reply never flip it back (live A-Z: office
    reply flipped to স্যার after a madam correction). Context
    is consulted only before any lock exists (e.g. restart)."""
    title = _title_correction(customer_text)
    if not title and sender and sender in _TITLE_LOCK:
        return _TITLE_LOCK[sender]
    if not title:
        said = " ".join(ln for ln in (context or "").splitlines()
                        if ln.startswith("customer:"))
        title = _title_correction(said)
    if not title:
        title = "ম্যাম" if any(h in (name or "").lower()
                               for h in FEMALE_HINTS) else "স্যার"
    if sender:
        _TITLE_LOCK[sender] = title
    return title


def _apply_locked_title(reply, name, sender=None, context="",
                        customer_text=""):
    """Swap any wrong title to the locked one (salam replies
    bypass add_respect, so they need this on their own)."""
    title = _locked_title(name, sender, context, customer_text)
    other = "ম্যাম" if title == "স্যার" else "স্যার"
    return (reply or "").replace(other, title)


def _varied_address(reply, title, sender=None, context="",
                    customer_text=""):
    """Human address, never a fixed prefix (Sha Ali 15 Dec 17:20:
    every reply starting "হ্যালো স্যার" is wrong/fixed).

    hi/hello alone never gets হ্যালো স্যার or a welcome pitch,
    even as the first message. Every reply rotates
    জি স্যার / no title / হ্যাঁ স্যার / title at end / no title, so
    respect is present but natural and never re-greets each time.
    """
    reply = reply.strip()
    if sender:
        turn = _ADDRESS_TURN.get(sender, 0)
        _ADDRESS_TURN[sender] = turn + 1
    else:
        turn = 0
    # Locked title only: the other title never goes out with
    # it (live: স্যার+ম্যাম in one reply). Replace, then dedupe.
    _other = "ম্যাম" if title == "স্যার" else "স্যার"
    reply = reply.replace(_other, title)
    # Double comma / double title never goes out (live dashboard).
    reply = re.sub(r",\s*,+", ",", reply)
    reply = re.sub(rf"({title})(\s*[,।]?\s*\1)+", r"\1", reply)
    _parts = reply.split(title)
    if len(_parts) > 2:  # title once only, keep the first
        reply = _parts[0] + title + "".join(_parts[1:])
        reply = re.sub(r"\s+([।,!?])", r"\1", reply)
        reply = re.sub(r",\s*([।!?])", r"\1", reply)
    reply = reply.lstrip(" ,")
    # A sorry that already carries the title is natural as-is.
    if reply.startswith(("দুঃখিত " + title, "সরি " + title)):
        return reply
    if title in reply:
        return reply  # already addressed once; never double স্যার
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
                    lines[i] = ln[:m.start()].rstrip(" ,") + f", {title}" + m.group(1)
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
    # Delivery charge asked but either amount missing (live:
    # "ঢাকার বাইরে, ম্যাম।"): direct fact whole, never partial.
    if _delivery_charge_ask(customer_text) and \
            not _delivery_charge_complete(reply):
        reply = DELIVERY_CHARGE_REPLY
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
    # keep its sorry — live correction replies lost it) and
    # never eat an amount ("১২০ টাকা, ম্যাম" lost its 120 live:
    # Bangla digits sit in the same Unicode block as letters).
    if not owner:
        reply = re.sub(r"(?<!দুঃখিত )(?<!সরি )([\u0980-\u09FF]+\s+){1,2}(স্যার|ম্যাম)(?=[,।!])",
                       lambda m: m.group(0) if any(w in m.group(0) for w in
                           ("দুঃখিত","সরি","হ্যালো","ভুল","টাকা"))
                           or re.search(r"[0-9০-৯]", m.group(0))
                           else "", reply)
    title = _locked_title(name, sender, context, customer_text)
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
    # Never truncate/drop sentences here (live mutilated
    # replies): length is validation's job, before sending.
    body = parts[0].strip()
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
    "income_history", "delivery_charge", "office_help",
    "customer_return",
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
        HUMAN_HANDOFF_PAUSED[sender] = now + handoff_pause_seconds()
        return "দুঃখিত, এই ভয়েসটাও স্পষ্ট শুনতে পাচ্ছি না। আপনি অপেক্ষা করুন, ৩০ মিনিটের মধ্যে কেউ এসে আপনার সাথে কথা বলবে।"
    print("Voice fail 3rd+ — human handoff already sent.", flush=True)
    return None

def _voice_fail_reset(sender):
    VOICE_FAILS.pop(sender, None)

def _clear_nonproduct_info(info):
    """Second-eye AI gate: ONLY a clearly read text/chat,
    logo/brand or app screen, with visible text and no
    sellable-product evidence. kind=other/empty/product is
    never clear — a sellable item must stay on the exact
    visual path (exact match or exact-not-found)."""
    info = info or {}
    return (info.get("kind") in ("text", "logo", "app_ui")
            and bool(str(info.get("visible_text") or "").strip())
            and not info.get("sku") and not info.get("name")
            and not info.get("candidates")
            and not info.get("ambiguous"))


def _find_product_reply(text, has_image=False, image_bytes=None, image_mime=None):
    """Exact live product reply, invalid-code reply, fallback, or None.

    Screenshot/photo order (Sha Ali: screenshot must be understood):
    1. caption SKU, then caption exact title;
    2. vision OCR of the screenshot — visible SKU first, then the
       visible exact title (main product; several products with no
       clear main one -> ask which, never guess);
    3. site visual search, exact match only — it runs and
       wins BEFORE any second-eye AI answer, even when OCR
       misread a product screenshot as text/logo/other.
    A similar product is never claimed at any step. Only a
    CLEAR text/chat/logo/app screenshot (visible text, no
    sellable item) returns (None, info) for the AI layer,
    and only after visual search found no exact product.
    Sellable/unclear pictures stay exact-or-exact-not-found,
    never a generic collection reply.
    Returns (reply_or_None, screenshot_info_or_None).
    Name/SKU/plain digits/link text: live public product endpoints.
    None = not a product query; normal FAQ/AI flow continues.
    """
    low = (text or "").lower()
    sku = extract_sku(text)
    if has_image:
        if sku:
            status, product = search_live_product_result(text)
            if status == "found" and product:
                return format_product_reply(product), None
            if status == "not_found":
                return INVALID_SKU_REPLY, None
        elif len((text or "").split()) >= 2 and not is_image_followup(text) \
                and is_likely_product_query(text) \
                and detect_intent(text, has_image=True) not in _PROTECTED_INTENTS:
            reply = _strict_name_reply(text)
            if reply:
                return reply, None
        info = extract_screenshot_product_info(
            image_bytes=image_bytes, image_mime=image_mime,
            caption=text) or {}
        if info.get("kind") in ("text", "app_ui", "logo", "other") \
                and info.get("sku"):
            # A visible SKU code in screenshot text still gets
            # its exact product reply first.
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply, None
            # Misread/unknown code: exact visual search below
            # decides; no generic AI answer for a coded item.
        if info.get("ambiguous"):
            cand_skus = {c["sku"] for c in info.get("candidates") or []
                          if c.get("sku")}
            if len(cand_skus) == 1:
                # Grid of colour variants of ONE product: the
                # visible SKU is the answer, never ask/not-found.
                reply = _strict_sku_reply(cand_skus.pop())
                if reply:
                    return reply, None
            # Several products: try exact visual/category match
            # first; ask which only if that also fails.
            status, product, keywords = visual_search_live(
                image_bytes, image_mime)
            if status == "found" and product:
                return format_product_reply(product), None
            return _ambiguous_screenshot_reply(info.get("candidates") or []), None
        if info.get("sku"):
            reply = _strict_sku_reply(info["sku"])
            if reply:
                return reply, None
            # Visible code not in TawZoon (or misread): try the
            # visible title, then visual — still exact only.
        if info.get("name") and not info.get("name_truncated"):
            reply = _strict_name_reply(info["name"])
            if reply:
                return reply, None
        status, product, keywords = visual_search_live(image_bytes, image_mime)
        if status == "found" and product:
            # Exact visual match wins over every OCR/second-eye
            # reading (live regression: product screenshot got
            # a generic hoodie reply, no SKU-34696/755).
            return format_product_reply(product), None
        if _clear_nonproduct_info(info):
            # Visual found no exact product AND OCR clearly
            # read a text/chat/logo/app screen (Skyline):
            # second-eye AI answers from that context.
            return None, info
        # STRICT: detected keywords / extracted names must never
        # claim a similar product, and a sellable/unclear item
        # (product/other/empty OCR, e.g. absent drone) never
        # gets a generic "available/collection" AI reply.
        if not info.get("kind"):
            info = dict(info); info["second_eye_needed"] = True
        if status == "not_found":
            return EXACT_NOT_FOUND_REPLY, info
        return PRODUCT_FALLBACK, info
    if sku:
        status, product = search_live_product_result(text)
        if status == "found" and product:
            return format_product_reply(product), None
        if status == "not_found":
            return INVALID_SKU_REPLY, None
        return PRODUCT_FALLBACK, None
    if any(word in low for word in _PROTECTED_TEXT):
        return None, None
    if detect_intent(text, has_image=has_image) in _PROTECTED_INTENTS:
        return None, None
    if not is_likely_product_query(text):
        return None, None
    status, product = search_live_product_result(text)
    if status == "found" and product:
        return format_product_reply(product), None
    # Category/unnamed product ask is conversational: AI asks
    # which exact one (home link appended by code), no template.
    return None, None



def find_product_reply(text, has_image=False, image_bytes=None,
                       image_mime=None):
    """Reply only (see _find_product_reply)."""
    return _find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime)[0]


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
                 ORDERS_LINK as _ORDERS, CART_LINK as _CART,
                 PAGE_LINK as _PAGE)
_INTENT_LINKS = {
    "registration_help": [_REG, _GUIDE], "download_help": [_DL],
    "app_help": [_GUIDE], "marketing": [_DASH],
    "dashboard_help": [_DASH], "balance_income": [_DASH],
    "withdraw": [_DASH], "courses_help": [_DASH],
    "campaign_video": [_DASH], "notifications_help": [_DASH],
    "profile_account": [_DASH], "create_website": [_DASH],
    "referral_help": [_DASH], "reference": [_DASH],
    "income_history": [_DASH],
    "support_help": [_DASH], "orders_tracking": [_ORDERS],
    "cart_checkout": [_CART], "login_help": [_LOGIN],
    "products_list": [_SITE], "all_products": [_SITE],
    "categories_help": [_SITE], "favorites_help": [_SITE],
    "home_shop": [_SITE],
}
_DETERMINISTIC_INTENTS = {"human_handoff", "order_help", "emergency"}
_PURE_PHRASES = {"greeting": ("assalamu alaikum", "assalamualaikum",
                 "আসসালামু আলাইকুম", "salam", "সালাম")}


def _is_pure(text, phrases):
    """True when the message is ONLY those phrases (a greeting
    plus a real question is not pure and must reach the AI)."""
    rest = " " + re.sub(r"[^\w\u0980-\u09ff ]", " ",
                        (text or "").lower()) + " "
    for p in sorted(phrases, key=len, reverse=True):
        rest = rest.replace(" " + p + " ", " ")
    return not rest.strip()


def _work_link_ask(text, context=""):
    """Interest/link/details licence for the 3 work links
    (live 16 Dec: "Hae" after reselling ask, category interest,
    "grup ba page link ta din", "website link ta din" and
    "বিস্তারিত জানতে চাই" all got NO download/register/guide
    links and Sha Ali had to send them manually). Product-
    specific link asks and download problems are excluded
    (handled separately)."""
    low = (text or "").lower()
    if any(w in low for w in ("product er link", "product link",
            "প্রোডাক্টের লিংক", "ei product", "এই প্রোডাক্ট", "sku",
            # Section link asks keep ONLY their own section link.
            "dashboard", "ড্যাশবোর্ড", "referral", "রেফারেল",
            "home page", "হোম পেজ", "login", "লগইন", "orders",
            "cart", "কার্ট", "profile", "প্রোফাইল", "balance",
            "ব্যালেন্স", "withdraw", "উত্তোলন", "course",
            "campaign", "notification")):
        return False
    if any(w in low for w in (
            "interested", "interest", "আগ্রহী", "bistarito",
            "বিস্তারিত", "details den", "details din",
            "details chai", "link den", "link din", "link ta din",
            "link ta den", "link daw", "link dao", "link pathao",
            "link chai", "লিংক দেন", "লিংক দিন", "লিংকটা দিন",
            "লিংক চাই", "website link", "page link", "group link",
            "app link", "grup", "ওয়েবসাইট লিংক", "পেজ লিংক",
            "গ্রুপ লিংক", "kivabe korbo", "কিভাবে করবো", "কীভাবে করব",
            "kivabe kaj", "কিভাবে কাজ", "comment korsilen",
            "কমেন্ট করছিলেন", "knock disilen", "নক দিছিলেন", "income korte",
            "ইনকাম করতে", "kaj korte", "কাজ করতে")):
        return True
    ctx = (context or "").lower()
    reselling_ctx = any(w in ctx for w in (
        "রিসেলিং", "reselling", "reseller", "কাজ শুরু"))
    if reselling_ctx and any(w in low for w in (
            "bujhtesi na", "bujtechi na", "বুঝতেছি না",
            "bujhte parsi na", "বুঝতে পারছি না", "kothay ki",
            "কোথায় কি", "kivabe", "কিভাবে")):
        return True
    if low.strip(" .!?") in ("hae", "ha", "hya", "ji", "হ্যাঁ",
            "জি", "yes", "ok", "accha", "আচ্ছা") and reselling_ctx:
        return True
    # Naming categories they want to sell, inside a reselling
    # conversation = interest; give links with the answer.
    if reselling_ctx and any(w in low for w in (
            "cosmetics", "jewellery", "jewelry", "saree", "shari",
            "fashion", "কসমেটিকস", "জুয়েলারি", "শাড়ি", "ফ্যাশন",
            "meyeder", "মেয়েদের")):
        return True
    return False


def _with_links(reply, intent, text="", context=""):
    """Code appends ONLY the exact link(s) this message needs.
    AI writes no links (validation rejects them). Work links
    only on explicit join/start or link-not-received resend;
    section ask gets its own link; unnamed product/availability
    gets home search link after the AI asks which product."""
    reply = re.sub(r"https?://\S+", "", reply)
    reply = re.sub(r"\n*প্রথমে অ্যাপ.*", "", reply, flags=re.S).strip()
    low = (text or "").lower()
    if intent == "download_help" or any(m in low for m in (
            "download hocche na", "download korte parsi na",
            "install hocche na", "app download", "ডাউনলোড হচ্ছে না",
            "ডাউনলোড করতে পারছি না", "অ্যাপ ডাউনলোড")):
        # App download problem: ONLY the download link — no
        # register/guide/work pitch (live: 3-link pitch).
        return reply.rstrip() + "\n" + _DL
    if ("pai nai" in low or "পাই নাই" in (text or "")) and (
            any(w in low for w in ("link", "লিংক", "download", "register"))
            or any(w in (context or "").lower() for w in
                   ("download", "register", "kaj", "কাজ"))):
        return reply + "\n\n" + LINKS_BLOCK
    # Specific link ask = that link, straight, no ghuiye-pechiye
    # (Sha Ali 16 Dec): page->page, website->website,
    # download->download, register->register, guide->guide.
    # In a reselling conversation the 3 work links follow too,
    # so the customer never has to ask again.
    _ctx_low = (context or "").lower()
    _reselling_ctx = any(w in _ctx_low for w in (
        "রিসেলিং", "reselling", "reseller", "কাজ শুরু", "kaj"))
    _specific = None
    if any(w in low for w in ("home page", "হোম পেজ")):
        _specific = None
    elif any(w in low for w in ("page link", "group link", "grup",
            "পেজ লিংক", "গ্রুপ লিংক", "facebook page",
            "ফেসবুক পেজ")):
        _specific = ("আমাদের ফেসবুক পেজ:", _PAGE)
    elif any(w in low for w in ("website link", "ওয়েবসাইট লিংক",
            "site link", "website ta din", "ওয়েবসাইটটা দিন")):
        _specific = ("আমাদের ওয়েবসাইট:", _SITE)
    elif any(w in low for w in ("download link", "ডাউনলোড লিংক",
            "app link", "অ্যাপ লিংক", "app ta din", "অ্যাপটা দিন")):
        _specific = ("অ্যাপ ডাউনলোড:", _DL)
    elif any(w in low for w in ("register link", "registration link",
            "রেজিস্ট্রেশন লিংক", "account link", "অ্যাকাউন্ট লিংক")):
        _specific = ("অ্যাকাউন্ট তৈরি:", _REG)
    elif any(w in low for w in ("guide link", "guideline link",
            "গাইডলাইন লিংক", "গাইড লিংক", "video link",
            "ভিডিও লিংক", "tutorial link")):
        _specific = ("গাইড ভিডিও:", _GUIDE)
    if _specific:
        out = reply.rstrip() + "\n\n" + _specific[0] + "\n" + _specific[1]
        if _reselling_ctx:
            out += "\n\n" + LINKS_BLOCK
        return out
    if _explicit_join(text) or _work_link_ask(text, context):
        if any(w in low for w in ("page link", "group link",
                "grup", "facebook", "পেজ লিংক", "গ্রুপ লিংক",
                "ফেসবুক")):
            # Page/group link ask: give the real Facebook Page
            # link too (Sha Ali 16 Dec: page link was missing).
            reply += "\n\nআমাদের ফেসবুক পেজ:\n" + _PAGE
        if intent == "products_work":
            reply += "\n\nসব প্রোডাক্ট এখানে দেখতে পারবেন:\n" + _SITE
        return reply + "\n\n" + LINKS_BLOCK
    if intent in ("registration_help", "download_help"):
        # Section ask: only that section's correct link(s).
        for link in _INTENT_LINKS[intent]:
            reply = reply.rstrip() + "\n" + link
        return reply
    links = list(_INTENT_LINKS.get(intent, []))
    if intent == "delivery_charge":
        links = []  # charge answered directly, no link dump
    elif intent in ("product_buy", "product_price") or \
            is_availability_question(text):
        links = [_SITE]
    for link in links:
        if link not in reply:
            reply = reply.rstrip() + "\n" + link
    return reply


def _apply_overrides(text, reply, context=""):
    """Only the exact salam is deterministic. Every other
    conversational answer is the AI's own understanding."""
    if "?product=SKU-" in reply or reply.strip() in (
            EXACT_NOT_FOUND_REPLY.strip(), INVALID_SKU_REPLY.strip()):
        return reply
    low = (text or "").lower()
    salam = any(w in low for w in ("assalamu", "salam")) or \
        "আসসালামু" in (text or "") or "সালাম" in (text or "")
    if salam and not reply.startswith("ওয়ালাইকুমুস সালাম"):
        if _is_pure(text, _PURE_PHRASES["greeting"]):
            return ("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। কেমন আছেন? "
                    "TawZoon নিয়ে কি জানতে চান?")
        reply = "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ।\n" + reply
    return reply


def _is_correction(text):
    """Memory-summary marker only (never writes a reply):
    remember that the customer corrected us, for AI context."""
    low = (text or "").lower()
    return any(m in low for m in (
        "bhul bujh", "vul bujh", "ভুল বুঝ", "na bhai", "না ভাই",
        "oita na", "ওইটা না", "ami bolchi", "আমি বলছি",
        "bujho nai", "বুঝো নাই", "vul reply", "ভুল রিপ্লাই"))

# Explicit join/start gate ONLY (link appending + no-pitch
# validation). It never writes a reply: conversation is AI.
_EXPLICIT_JOIN = ("kaj korte chai", "কাজ করতে চাই", "kaj chai",
                  "কাজ চাই", "join korte", "join korbo", "যোগ দিতে",
                  "যোগ দিব", "shuru korte", "শুরু করতে",
                  "kivabe shuru", "কিভাবে শুরু", "কীভাবে শুরু",
                  "account khul", "অ্যাকাউন্ট খুল", "register",
                  "রেজিস্ট্রেশন",
                  "office e giye kaj", "অফিসে গিয়ে কাজ",
                  "office theke kaj", "অফিস থেকে কাজ",
                  "kaj shuru", "কাজ শুরু", "reseller hote",
                  "রিসেলার হতে", "moderator hote", "মডারেটর হতে",
                  "ami kaj korte cai", "kaj korte cai")
def _explicit_join(text):
    low = (text or "").lower()
    return any(w in low for w in _EXPLICIT_JOIN)


def _office_work_text(text):
    """Office AND work asked, text or voice transcript —
    both parts must be answered (Mohammadpur + reselling/
    reference). Explicit join/start is not this."""
    low = (text or "").lower()
    if _explicit_join(text):
        return False
    return any(w in low for w in ("office", "অফিস", "ofis")) and \
        any(w in low for w in (
            "ki kaj", "কি কাজ", "কী কাজ", "kaj koren", "কাজ করেন",
            "kaj hoy", "কাজ হয়", "ki koren", "কি করেন",
            "ekhane", "এখানে", "apnara", "আপনারা", "kaj ki",
            "কাজ কি", "ki hoy", "কি হয়", "কী হয়", "resell",
            "রিসেল", "kajer", "কাজের"))


_REFERENCE_INCOME_REPLY = (
    "আপনার রেফারেল লিংক দিয়ে কেউ যোগ দিয়ে টিমে কাজ করলে, "
    "টিমের বিক্রি থেকে কমিশন আপনার অ্যাকাউন্টে যোগ হবে। "
    "ড্যাশবোর্ডের রেফারেল অংশে আপনার কোড, শেয়ার লিংক আর "
    "রেফারেল ইনকাম দেখতে পারবেন।")
_BALANCE_REPLY = (
    "ড্যাশবোর্ডে ঢুকলেই আপনার ব্যালেন্স দেখতে পারবেন। "
    "ওখানে মোট কমিশন, মোট উত্তোলন আর পেন্ডিং উত্তোলনও "
    "দেখা যাবে।")


def _reference_income_ask(text, intent=""):
    low = (text or "").lower()
    return intent in ("reference", "referral_help") or any(
        m in low for m in ("reference income", "referral income",
                           "রেফারেন্স ইনকাম", "রেফারেল ইনকাম",
                           "reference theke income",
                           "referral theke income"))


def _guard_reply(text, reply, context=""):
    """Last guard before sending: an office+work answer that
    omits the work (or is only a generic sorry, live voice
    defect) is completed with the known fact; a madam/sir
    correction reply that blames the customer becomes the
    clean acknowledgement. Everything else passes through."""
    if (_delivery_charge_ask(text)
            or detect_intent(text) == "delivery_charge") and \
            not _delivery_charge_complete(reply):
        # Live truncation "ঢাকার বাইরে, ম্যাম।" (120 missing):
        # incomplete delivery answer -> direct fact whole.
        return DELIVERY_CHARGE_REPLY
    if _office_work_text(text):
        if "মোহাম্মদপুর" in reply and any(
                w in reply for w in ("রিসেলিং", "রেফারেন্স")):
            return reply
        if "মোহাম্মদপুর" in reply:
            return reply.rstrip() + \
                " এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।"
        return intent_reply("office_help")
    _want = _title_correction(text)
    if _want and (any(m in reply for m in (
            "আগে বলেননি", "আগে বলেন নাই", "বলেননি কেন",
            "বলেন নাই কেন", "বলা উচিত ছিল", "আপনার ভুল",
            "আপনি ভুল বলেছেন", "জানাননি কেন"))
            or re.search(r"(?:আপনাকে[^।]{0,40})?(?:আর\s+)?কখনো"
                         r"[^।]{0,40}(?:বলা|ডাকা)\s+হবে\s+না"
                         r"|আপনাকে\s+আর\s+(?:বলব|ডাকব)\s+না",
                         reply or "")):
        # Wrong semantics ("আপনাকে আর কখনো বলা হবে না") or
        # blame: clean acknowledgement only.
        return (f"ঠিক আছে, এখন থেকে {_want} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    if _reference_income_ask(text, detect_intent(text)) and (
            any(m in reply for m in (
                "চেক করে জানাচ্ছি", "দেখে বলছি", "দেখে জানাচ্ছি",
                "জেনে জানাচ্ছি", "জেনে বলছি", "অপেক্ষা করুন",
                "পরে জানাচ্ছি", "পরে জানাব"))
            or not any(w in reply for w in (
                "রেফারেল", "রেফারেন্স", "কমিশন", "টিম"))):
        # Known fact: direct answer, never a stall.
        return _REFERENCE_INCOME_REPLY
    if ("balance" in (text or "").lower()
            or "ব্যালেন্স" in (text or "")) and re.search(
            r"(?:লিংকে|ড্যাশবোর্ডে|অংশে|পেজে)\s*।\s*$",
            reply or ""):
        return _BALANCE_REPLY
    return reply

_AI_DOWN = ("একটু চেক করে জানাচ্ছি।",
            "দাঁড়ান, বিষয়টা দেখে বলছি।",
            "এক মিনিট, ঠিকটা জেনে জানাচ্ছি।")
def _ai_down_fallback(context=""):
    """Providers down: one short honest line, varied — never a
    saved pitch/FAQ/clarify template."""
    return _AI_DOWN[(context or "").count("business:") % len(_AI_DOWN)]


def _known_topic_fallback(text, intent, context=""):
    """AI truly unavailable: known facts still get a strong
    direct answer (Sha Ali 15 Dec evening: weak stall replies
    after strict validation). Only unknown topics stall.
    Returns None when no known-topic answer fits."""
    low = (text or "").lower()
    ctx = (context or "").lower()
    if intent == "delivery_charge":
        return intent_reply("delivery_charge")
    if intent == "download_help" or any(m in low for m in (
            "download hocche na", "download korte parsi na",
            "install hocche na", "ডাউনলোড হচ্ছে না",
            "ডাউনলোড করতে পারছি না")):
        return intent_reply("download_help")
    _want = _title_correction(text)
    if _want:
        return (f"ঠিক আছে, এখন থেকে {_want} বলেই ডাকব। "
                "বলুন, কী জানতে চান?")
    if _reference_income_ask(text, intent):
        return _REFERENCE_INCOME_REPLY
    if intent == "balance_income" or "balance" in low \
            or "ব্যালেন্স" in (text or ""):
        return _BALANCE_REPLY
    if "hoodie" in low or "হুডি" in (text or ""):
        return ("হুডির দাম ডিজাইন অনুযায়ী আলাদা হয়, তাই কোন "
                "হুডিটা নিতে চান সেটার ছবি, নাম বা কোডটা "
                "পাঠাবেন? পেলেই ওইটার সঠিক দাম, সাইজ আর লিংক "
                "জানিয়ে দিচ্ছি।")
    if intent == "office_help" or _office_work_text(text):
        return intent_reply("office_help")
    if any(m in low for m in ("assa bujsi", "accha bujhsi",
            "আচ্ছা বুঝছি", "akhone ki", "ekhon ki hoy",
            "এখন কি হয়", "এখন কী হয়")):
        if any(w in ctx for w in ("hoodie", "হুডি", "product",
                                  "প্রোডাক্ট", "dam", "দাম")):
            return ("এখন প্রোডাক্টটার ছবি, নাম বা কোডটা পাঠাবেন, "
                    "নাকি অন্য কিছু জানতে চান?")
        return "এখন কোনটা জানতে চান, নাকি অন্য কিছু নিয়ে বলবেন?"
    if any(m in low for m in ("bujlam na", "bujhlam na",
            "বুঝলাম না", "বুঝি নাই")):
        return ("সহজ করে আবার বলছি, আগের কথাটার কোন অংশটা "
                "আবার বুঝিয়ে বলব?")
    if any(m in low for m in ("k apny", "ke apni", "কে আপনি",
            "tumi ki ai", "মানুষ নাকি", "manush naki")):
        return ("আমি TawZoon-এর এজেন্ট, আপনার কথা শুনে "
                "সাহায্য করছি। বলুন, কী জানতে চান?")
    return None


def build_reply(text, has_image=False, image_bytes=None, image_mime=None, context=""):
    """AI-first conversation (Sha Ali 15 Dec: no rules here/
    there — AI understands the customer's words + context and
    replies short, human, in its own wording).

    Deterministic ONLY: exact product/SKU/picture search +
    selling price + exact link (find_product_reply), exact
    salam (override), order steps / emergency facts, human
    handoff + owner pause gates (handler), duplicate/claim,
    and exact link appending (_with_links). Greeting, identity,
    bujlam/mane, office, scolding, frustration, outside topic,
    correction, category price and every FAQ topic go to the
    AI with full context + facts; ai.validate_reply enforces
    short/varied-address/agent/sorry/office/no-pitch/link rules.
    AI down: one short honest check-kore-janacchi, varied.
    """
    product_reply, shot_info = _find_product_reply(
        text, has_image=has_image, image_bytes=image_bytes,
        image_mime=image_mime)
    if product_reply and has_image and (shot_info or {}).get(
            "second_eye_needed") and product_reply in (
            EXACT_NOT_FOUND_REPLY, PRODUCT_FALLBACK):
        # OCR read nothing and exact visual search already ran
        # without an exact win. Second eye is a STRUCTURED
        # classification only: it may open the AI answer path
        # solely for a clear text/chat/logo/app picture. A
        # sellable/unclear item (or any free-form generic
        # reply) keeps exact-not-found — never "collection
        # available" for an absent product.
        clear = classify_clear_nonproduct_picture(
            image_bytes=image_bytes, image_mime=image_mime,
            caption=text)
        if _clear_nonproduct_info(clear):
            print("Second eye: clear text/logo/chat picture.",
                  flush=True)
            shot_info = clear
            product_reply = None
    if product_reply:
        return product_reply
    intent = detect_intent(text, has_image=has_image)
    if intent in _DETERMINISTIC_INTENTS:
        return intent_reply(intent)  # order steps/emergency facts
    if has_image:
        # Non-product screenshot (comment/chat/text/app/other):
        # AI reads the screenshot text + caption and answers in
        # that context — never exact-product-not-found. Product
        # photos never reach here (exact search above unchanged).
        visible = (shot_info or {}).get("visible_text") or ""
        if visible or (shot_info or {}).get("kind"):
            message = (
                "Customer sent a picture that is NOT a product "
                "photo (logo/brand mark, comment/chat/text/app "
                "screen or other picture). Look at it, read ALL "
                "visible text/logo/context in it, and "
                "answer the customer caption in that context, in "
                "Bangla, short and natural. Never say an exact "
                "product was not found, never invent a product, "
                "price or SKU. If they ask what products there "
                "are, say many kinds of products/categories are "
                "on TawZoon and the home link below shows them "
                "all; if the screenshot is about reselling/work "
                "interest, mention wholesale-rate reselling "
                "briefly. Write no links yourself.\n"
                f"Screenshot text: {visible}\n"
                f"Customer caption: {text or '(no caption)'}")
        else:
            message = (text or "Customer sent this screenshot. "
                       "Explain in Bangla what this screen shows "
                       "and help with it.")
        reply, provider = get_ai_reply(
            message, image_bytes=image_bytes,
            image_mime=image_mime, context=context)
        if reply:
            print(f"Answered by {provider} (screenshot).", flush=True)
            out = _with_links(reply, intent, text, context)
            # Reselling-interest screenshot + products/work ask:
            # home link (above) plus the work links, as fits.
            ctx_all = (visible + " " + (text or "")).lower()
            if intent in ("products_list", "all_products",
                          "products_work") and any(
                    w in ctx_all for w in (
                        "রিসেল", "resell", "পাইকারি",
                        "কাজ করতে আগ্রহী", "kaj korte")) \
                    and _DL not in out:
                if _SITE not in out:
                    out = out.rstrip() + "\n" + _SITE
                out = out.rstrip() + "\n\n" + LINKS_BLOCK
            return out
        return _with_links(_ai_down_fallback(context), intent, text, context)
    reply, provider = get_ai_reply(text, context=context)
    if reply:
        print(f"Answered by {provider} (intent={intent}).", flush=True)
        return _with_links(_guard_reply(text, reply, context),
                           intent, text, context)
    known = _known_topic_fallback(text, intent, context)
    if known:
        print(f"AI unavailable, known-topic answer (intent={intent}).")
        return _with_links(known, intent, text, context)
    print(f"AI unavailable, short honest fallback (intent={intent}).")
    return _with_links(_ai_down_fallback(context), intent, text, context)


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
        try:
            msgs = (r.json() or {}).get("messages") or []
            if msgs and msgs[0].get("id"):
                return msgs[0]["id"]
        except Exception:
            pass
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
    recipient = _sender_recipient(str(recipient or "")) \
        or str(recipient or "")
    payload = {"messaging_product": "whatsapp",
               "recipient_type": "individual",
               "type": "text",
               "text": {"preview_url": True, "body": text[:4096]}}
    if _is_bsuid(recipient):
        payload["recipient"] = recipient
    elif _is_phone(recipient):
        payload["to"] = recipient
    else:
        print("No valid recipient id — message not sent.",
              flush=True)
        return False
    return _post(payload)


def send_template(recipient, template, lang, params):
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
               "to": str(recipient), "type": "template",
               "template": {"name": template, "language": {"code": lang},
                            "components": [{"type": "body", "parameters": [
                                {"type": "text", "text": str(x)} for x in params]}]}}
    return _post(payload)


def send_image_url(recipient, url, caption=""):
    return _post({"messaging_product": "whatsapp", "recipient_type": "individual",
                  "to": str(recipient), "type": "image",
                  "image": {"link": url, "caption": caption[:1024]}})


if __name__ == "__main__":
    if not VERIFY_TOKEN or not WHATSAPP_TOKEN:
        print("ERROR: VERIFY_TOKEN and WHATSAPP_TOKEN must be set "
              "(see .env.example / README.md). Sha Ali pastes them himself.")
        sys.exit(1)
    print(f"TawZoon WhatsApp Bot starting... Phone Number ID: {PHONE_NUMBER_ID}")
    app.run(host="0.0.0.0", port=PORT)
