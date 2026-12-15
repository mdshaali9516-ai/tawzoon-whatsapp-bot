"""Simulated WhatsApp webhook tests. Send + AI mocked. Run: python3 test_whatsapp_bot.py"""
import os, sys, time
os.environ["VERIFY_TOKEN"] = "test-verify"
os.environ["WHATSAPP_TOKEN"] = "test-token"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot
import product_search

SENT, READ = [], []
bot.send_message = lambda to, text: SENT.append((to, text)) or True
bot.mark_read_typing = lambda mid: READ.append(mid)
bot.get_ai_reply = lambda *a, **k: (None, None)  # force FAQ fallback
bot.fetch_image_bytes = lambda mid: (b"fakejpg", "image/jpeg")

client = bot.app.test_client()
n = [0]
def payload(text=None, wa="8801700000001", name="Alisa Rahman", mtype="text", extra=None, field="messages"):
    n[0] += 1
    msg = {"from": wa, "id": f"wamid.{n[0]}", "timestamp": "1", "type": mtype}
    if mtype == "text": msg["text"] = {"body": text}
    if extra: msg.update(extra)
    return {"object": "whatsapp_business_account", "entry": [{"id": "1598813264615018",
        "changes": [{"field": field, "value": {
            "messaging_product": "whatsapp",
            "metadata": {"phone_number_id": "939894912539389"},
            "contacts": [{"profile": {"name": name}, "wa_id": wa}],
            "messages": [msg]}}]}]}

def send(p):
    before = len(SENT)
    r = client.post("/webhook", json=p)
    assert r.status_code == 200, r.status_code
    return SENT[before:]

fails = []
total = [0]
def check(label, cond, detail=""):
    total[0] += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f" :: {detail}"))
    if not cond: fails.append(label)

# health + verify
check("health", client.get("/").status_code == 200)
check("verify ok", client.get("/webhook?hub.mode=subscribe&hub.verify_token=test-verify&hub.challenge=42").data == b"42")
check("verify bad", client.get("/webhook?hub.mode=subscribe&hub.verify_token=x&hub.challenge=42").status_code == 403)

r = send(payload("hello")); check("hello ma'am, no name", r and r[0][1].startswith("হ্যালো ম্যাম") and "Alisa" not in r[0][1], r)
r = send(payload("ami kaj korte cai", wa="8801700000002", name="Tanvir"))
check("kaj links once each", r and r[0][1].count("tawzoon.ai.studio/download") == 1 and r[0][1].count("tawzoon.ai.studio/register") == 1 and "youtube.com/shorts" in r[0][1], r)
r = send(payload("pai nai", wa="8801700000002", name="Tanvir"))
check("pai nai resends links", r and "tawzoon.ai.studio/download" in r[0][1], r)
r = send(payload("Assalamualaikum", wa="8801700000003", name="Rahim"))
check("full salam", r and "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ" in r[0][1], r)
r = send(payload("malik ke", wa="8801700000003", name="Rahim"))
check("owner Sha Ali kept", r and "শাহ আলী" in r[0][1], r)
r = send(payload("order kivabe", wa="8801700000004", name="Rahim"))
check("order reply", r and "ড্যাশবোর্ডে" in r[0][1], r)
r = send(payload("customer er tottho ki ki nibo", wa="8801700000004", name="Rahim"))
check("customer form", r and "মোবাইল নাম্বার:" in r[0][1] and "পরিমাণ:" in r[0][1], r)
r = send(payload("moderator hote chai", wa="8801700000005", name="Sadia"))
check("moderator wording+links", r and "আপাতত মডারেটর লাগতেছে না" in r[0][1] and "download" in r[0][1], r)
r = send(payload("product kinbo", wa="8801700000006", name="Rahim"))
check("product fallback no number", r and "01337176925" not in r[0][1] and "tawzoon.ai.studio/" in r[0][1], r)

# image / button / interactive / sticker-ish
r = send(payload(mtype="image", extra={"image": {"id": "m1", "caption": "eta nibo"}}, wa="8801700000007", name="Rahim"))
check("image caption fallback no number", r and "01337176925" not in r[0][1] and "tawzoon.ai.studio/" in r[0][1], r)
r = send(payload(mtype="button", extra={"button": {"text": "kaj korte chai"}}, wa="8801700000008", name="Rahim"))
check("button text", r and "download" in r[0][1], r)
r = send(payload(mtype="interactive", extra={"interactive": {"type": "button_reply",
    "button_reply": {"id": "1", "title": "hello"}}}, wa="8801700000009", name="Rahim"))
check("interactive reply", bool(r), r)
r = send(payload(mtype="audio", extra={"audio": {"id": "a1"}}, wa="8801700000010", name="Rahim"))
check("audio asks write", r and "লিখে" in r[0][1], r)

# dedupe
p = payload("hello", wa="8801700000011", name="Rahim")
check("first ok", len(send(p)) == 1)
check("duplicate ignored", len(send(p)) == 0)

# owner echo pause 1 min, other chat unaffected, resume after expiry
echo = {"object": "whatsapp_business_account", "entry": [{"changes": [{
    "field": "smb_message_echoes", "value": {"message_echoes": [
        {"from": "8801337176925", "to": "8801700000012", "id": "wamid.echo1",
         "type": "text", "text": {"body": "ami nije kotha bolchi"}}]}}]}]}
client.post("/webhook", json=echo)
check("owner pause silent", len(send(payload("hello", wa="8801700000012", name="Rahim"))) == 0)
check("other chat replies", len(send(payload("hello", wa="8801700000013", name="Rahim"))) == 1)
bot.HUMAN_PAUSED["8801700000012"] = time.time() - 1
check("resumes after 1 min", len(send(payload("hello", wa="8801700000012", name="Rahim"))) == 1)

# human handoff
r = send(payload("manusher sathe kotha bolbo", wa="8801700000014", name="Rahim"))
check("handoff reply no number", r and "01337176925" not in r[0][1], r)
check("handoff pause", len(send(payload("hello", wa="8801700000014", name="Rahim"))) == 0)

# statuses ignored, wrong object ignored
st = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages",
      "value": {"statuses": [{"id": "wamid.x", "status": "read"}]}}]}]}
check("status ignored", len(send(st)) == 0)
check("read/typing marked", len(READ) > 0)

# --- A-to-Z panel knowledge (FAQ fallback path) ---
panel_cases = [
    ("dashboard e ki ki ache", "ব্যালেন্স"),
    ("order tracking kivabe", "পেন্ডিং"),
    ("cart e profit hisab", "সেল প্রাইস"),
    ("balance income history", "ইনকাম হিস্ট্রি"),
    ("course video kothay", "অ্যাকাউন্ট খোলা"),
    ("campaign video generator", "ভিডিও জেনারেটর"),
    ("notification kivabe dekhbo", "নোটিশ"),
    ("profile edit password", "পাসওয়ার্ড"),
    ("create website shop link", "শপের"),
    ("withdraw kivabe", "উত্তোলনযোগ্য"),
]
for i, (q, needle) in enumerate(panel_cases):
    r = send(payload(q, wa=f"88017000002{i:02d}", name="Rahim"))
    check(f"panel {q}", r and needle in r[0][1] and "01337176925" not in r[0][1], r)

# hello must not trigger salam; salam only when customer greets first
r = send(payload("hello", wa="8801700000300", name="Rahim"))
check("hello no salam", r and "ওয়ালাইকুম" not in r[0][1], r)

# --- product exact search with mock live catalog ---
CATALOG = [
    {"name": "Premium Solid Hoodie", "sku": "29968", "price": 850,
     "stock": 12, "url": "https://tawzoon.ai.studio/example-live-link"},
    {"name": "Premium Contrast Hoodie", "sku": "29969", "price": 900,
     "stock": 3, "url": "https://tawzoon.ai.studio/example-live-link-2"},
]
bot.search_live_product = lambda q: product_search.search_products(q, catalog=CATALOG)
r = send(payload("Premium Solid Hoodie dam koto", wa="8801700000301", name="Rahim"))
check("product name exact", r and "Premium Solid Hoodie" in r[0][1] and "850" in r[0][1] and "example-live-link" in r[0][1] and "01337176925" not in r[0][1], r)
r = send(payload("SKU-29968", wa="8801700000302", name="Rahim"))
check("product sku exact", r and "29968" in r[0][1] and "example-live-link" in r[0][1], r)
r = send(payload("lal jama kinbo", wa="8801700000303", name="Rahim"))
check("product no-match fallback", r and "tawzoon.ai.studio/" in r[0][1] and "example-live-link" not in r[0][1], r)
check("fuzzy too-different rejected", product_search.search_products("blue saree", catalog=CATALOG) is None)
check("bangla digit sku", product_search.extract_sku("SKU-২৯৯৬৮") == "29968")

# image -> extracted query -> exact catalog match only
bot.extract_product_query_from_image = lambda **k: "Premium Solid Hoodie"
r = send(payload(mtype="image", extra={"image": {"id": "m2", "caption": "eta"}}, wa="8801700000304", name="Rahim"))
check("image extracted exact match", r and "Premium Solid Hoodie" in r[0][1] and "example-live-link" in r[0][1], r)
bot.extract_product_query_from_image = lambda **k: "unknown thing"
r = send(payload(mtype="image", extra={"image": {"id": "m3", "caption": ""}}, wa="8801700000305", name="Rahim"))
check("image no-match fallback", r and "tawzoon.ai.studio/" in r[0][1] and "example-live-link" not in r[0][1], r)

# work intent still gets links, not product fallback
r = send(payload("ami kaj korte cai", wa="8801700000306", name="Tanvir"))
check("work links unchanged", r and r[0][1].count("tawzoon.ai.studio/download") == 1 and "সার্চ আইকনে" not in r[0][1], r)


print(f"\n{total[0]} checks, {len(fails)} failures" + ("" if fails else " — ALL PASS"))
sys.exit(1 if fails else 0)
