"""Simulated WhatsApp webhook tests. Send + AI mocked. Run: python3 test_whatsapp_bot.py"""
import os, sys, time
os.environ["VERIFY_TOKEN"] = "test-verify"
os.environ["WHATSAPP_TOKEN"] = "test-token"
# Pause env overrides are tested explicitly at the end; start
# from the 600s defaults whatever the shell/Railway env says.
os.environ.pop("HANDOFF_PAUSE_SECONDS", None)
os.environ.pop("MANUAL_PAUSE_SECONDS", None)
import tempfile as _tf
os.environ["SEEN_MESSAGE_IDS_FILE"]=_tf.mkstemp(prefix="wa-seen-test-")[1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot
bot.FOLLOWUP_WAIT_SECONDS=1
import product_search
import ai

SENT, READ = [], []
_real_send_message = bot.send_message
bot.send_message = lambda to, text: SENT.append((to, text)) or True
bot.mark_read_typing = lambda mid: READ.append(mid)
def _mock_ai_understand(text, context="", **k):
    """Mocked AI: understands topic/context, replies short in
    its OWN varied wording (not bot templates)."""
    t=(text or "").lower(); ctx=(context or "").lower()
    def R(x): return (x,"mock-ai")
    if "bhul bujh" in t and "office" in t: return R("দুঃখিত, আমি ভুল বুঝেছিলাম। অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে।")
    if t.strip("!. ") in ("hi","hello","hey","হ্যালো","হাই"): return R("বলুন, শুনছি।")
    if any(w in t for w in ("k apny","ke apni","কে আপনি","tumi ki ai","আপনার নাম")): return R("আমি TawZoon-এর এজেন্ট, আপনার কথা শুনে সাহায্য করছি।")
    if "bujlam na" in t or "bujhi nai" in t:
        return R("সহজ করে বলি, কোন প্রোডাক্টটা জানলেই দামটা বলতে পারব। কোন অংশটা আবার বলব?" if "product" in ctx or "hoodie" in ctx else "সহজ করে বলি, আগের কথাটাই আবার বলছি। কোন অংশটা বুঝেন নাই?")
    if "many ki" in t or "mane ki" in t: return R("মানে আগের কথাটার অর্থটাই সহজ করে বলছি। কোনটা আবার বলব?")
    if "akhone ki hoy" in t or "ekhon ki hobe" in t: return R("এখন প্রোডাক্টটার ছবি, নাম বা কোড পাঠালেই দামটা জানিয়ে দিচ্ছি।")
    if any(w in t for w in ("vul reply","faltu service","baje service")):
        return R("দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম। অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে।" if "office" in t else "দুঃখিত, ভুল রিপ্লাই দিয়ে ফেলেছিলাম। ঠিকটা এখনই বলছি, কোনটা জানতে চান?")
    if "office" in t or "অফিস" in t:
        return R("মোহাম্মদপুরেই অফিস, রিসেলিং আর রেফারেন্সের কাজ চলে ওখানে।" if "মোহাম্মদপুর" in ctx else "অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে। ওখানে রিসেলিং আর রেফারেন্সের কাজ চলে।")
    if "weather" in t or "আবহাওয়া" in t: return R("আজকের আবহাওয়ার ঠিক খবরটা আমার কাছে নাই। বাইরে গেলে আবহাওয়া অ্যাপটা দেখে নিলে ভালো হবে।")
    if "khela" in t or "খেলা" in t: return R("খেলার লাইভ খবরটা আমার কাছে নাই, ভুল স্কোর বলতে চাই না।")
    if "bhul bujh" in t and "office" in t: return R("দুঃখিত, আমি ভুল বুঝেছিলাম। অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে।")
    if "na bhai" in t or "bhul bujh" in t: return R("দুঃখিত, ভুল বুঝেছিলাম। কোন প্রোডাক্টটার দাম জানতে চান, ছবি, নাম বা কোডটা পাঠাবেন?")
    if "hoodie" in t or "হুডি" in t: return R("হুডির দাম ডিজাইন অনুযায়ী আলাদা। কোন হুডিটা, ছবি, নাম বা কোডটা পাঠাবেন?")
    if any(w in t for w in ("product ta ache","product ache","ata ase","eta ache","এটা আছে","প্রোডাক্টটা আছে")): return R("কোন প্রোডাক্টটা বলছেন, ছবি, নাম বা কোডটা পাঠাবেন? পেলেই খুঁজে জানাচ্ছি।")
    if "malik ke" in t or "মালিক কে" in t: return R("TawZoon অ্যাপের মালিক শা আলী।")
    if "tottho" in t or "তথ্য" in t: return R("নাম:\nমোবাইল নাম্বার:\nজেলা:\nথানা/উপজেলা:\nগ্রাম/এলাকা:\nবাসা/হোল্ডিং:\nপ্রোডাক্টের নাম:\nপরিমাণ:")
    if "moderator" in t or "মডারেটর" in t: return R("আপাতত মডারেটর লাগতেছে না, লাগলে জানিয়ে দেব।")
    if "ferot" in t or "return" in t or "ফেরত" in t: return R("কাস্টমার না নিলে ডেলিভারি চার্জটা আপনাকে বহন করতে হবে।")
    if "income history" in t: return R("ইনকাম হিস্ট্রি ড্যাশবোর্ডেই তারিখ ধরে দেখতে পারবেন।")
    if "course" in t: return R("কোর্সে অ্যাকাউন্ট খোলা থেকে অর্ডার পর্যন্ত ভিডিও আছে।")
    if "campaign" in t: return R("ক্যাম্পেইনে ভিডিও জেনারেটর দিয়ে ভিডিও বানাতে পারবেন।")
    if "notification" in t: return R("নোটিশগুলো ড্যাশবোর্ডের নোটিফিকেশনে দেখতে পারবেন।")
    if "profile" in t or "password" in t: return R("প্রোফাইল থেকে তথ্য আর পাসওয়ার্ড বদলাতে পারবেন।")
    if "create website" in t: return R("নিজের শপের লিংক ড্যাশবোর্ড থেকেই পাবেন।")
    if "withdraw" in t: return R("উত্তোলনযোগ্য ব্যালেন্স ড্যাশবোর্ডে টাকা উত্তোলনে দেখাবে।")
    if "referral" in t or "রেফারেল" in t: return R("রেফারেল কোড আর রেফারেল ইনকাম ড্যাশবোর্ডে পাবেন।")
    if "favourite" in t or "favorite" in t: return R("পছন্দের প্রোডাক্ট হোম পেজেই পাবেন।")
    if "category" in t: return R("সব ক্যাটাগরি হোম পেজেই সাজানো আছে।")
    if "all products" in t or "ki ki product" in t: return R("সব প্রোডাক্ট হোম পেজে দেখতে পারবেন।")
    if "home page" in t: return R("হোম পেজের লিংকটা নিচে দিলাম।")
    if "help" in t or "support" in t: return R("সাপোর্টের বিষয়টা এখানে বললেই সাহায্য করছি।")
    _fr={"kisu":"আচ্ছা, কোন বিষয়টা নিয়ে বলছেন, প্রোডাক্ট, অর্ডার, নাকি কাজ?",
         "na":"ঠিক আছে, জোর করব না। দরকার হলে বলবেন।",
         "faltu":"দুঃখিত, কোন প্রোডাক্টটা নিয়ে বলছেন, ছবি, নাম বা কোডটা বললেই দেখছি।" if "hoodie" in ctx else "দুঃখিত, সার্ভিসটা বাজে লেগেছে বুঝছি। কোনটা ঠিক করে বলব?",
         "jotosob":"দুঃখিত, বাড়তি কথা বলছি না। যেটা লাগবে শুধু সেটাই বলুন।",
         "khub baje service":"সরি, এমন হওয়ার কথা ছিল না। এখন কোনটা জানতে চান বলুন, ঠিকটা বলছি।"}
    if t.strip("!. ") in _fr: return R(_fr[t.strip("!. ")])
    if any(w in t for w in ("kaj korte","কাজ করতে","join","shuru")): return R("কাজটা শুরু করা সহজ, ধাপগুলো নিচে দিলাম।")
    if "order" in t and ("hello" in t or "kobe" in t or "ashbe" in t): return R("অর্ডারটার নাম্বারটা দিলেই কবে আসবে দেখে জানাচ্ছি।")
    if "pai nai" in t: return R("দুঃখিত, লিংকগুলো আবার পাঠিয়ে দিচ্ছি।")
    return R("বুঝছি, ওই বিষয়টাই দেখে জানাচ্ছি।")
bot.get_ai_reply = _mock_ai_understand

bot.fetch_image_bytes = lambda mid: (b"fakejpg", "image/jpeg")
bot.extract_screenshot_product_info = lambda **k: {}
bot.classify_clear_nonproduct_picture = lambda **k: None

client = bot.app.test_client()
n = [0]
def payload(text=None, wa="8801700000001", name="Alisa Rahman", mtype="text", extra=None, field="messages"):
    n[0] += 1
    msg = {"from": wa, "id": f"wamid.{n[0]}", "timestamp": str(int(time.time())), "type": mtype}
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

r = send(payload("hello")); check("hello first short no welcome pitch", r and len(r[0][1])<60 and "স্বাগতম" not in r[0][1] and "রিসেলিং" not in r[0][1] and "হ্যালো" not in r[0][1] and "Alisa" not in r[0][1], r)
r = send(payload("ami kaj korte cai", wa="8801700000002", name="Tanvir"))
check("kaj links once each", r and r[0][1].count("tawzoon.ai.studio/download") == 1 and r[0][1].count("tawzoon.ai.studio/register") == 1 and "youtube.com/shorts" in r[0][1], r)
r = send(payload("pai nai", wa="8801700000002", name="Tanvir"))
check("pai nai resends links", r and "tawzoon.ai.studio/download" in r[0][1], r)
r = send(payload("Assalamualaikum", wa="8801700000003", name="Rahim"))
check("full salam first", r and r[0][1].startswith("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ"), r)
r = send(payload("malik ke", wa="8801700000003", name="Rahim"))
check("owner Sha Ali no H", r and "শা আলী" in r[0][1] and "শাহ আলী" not in r[0][1], r)
r = send(payload("order kivabe korbo", wa="8801700000004", name="Rahim"))
check("order steps deterministic", r and "tawzoon.ai.studio/dashboard" in r[0][1]
      and "গাইডলাইন ভিডিও" in r[0][1] and "প্রোডাক্টে ক্লিক" in r[0][1]
      and "সাইজ সিলেক্ট" in r[0][1] and "কার্টে" in r[0][1]
      and "কাস্টমারের তথ্য" in r[0][1] and "মোবাইল নাম্বার" in r[0][1]
      and "অর্ডার কনফার্ম" in r[0][1] and "01337176925" not in r[0][1]
      and "youtube.com/shorts" not in r[0][1], r)
r = send(payload("অর্ডার কিভাবে করবো", wa="8801700000601", name="Rahim"))
check("order steps bangla", r and "tawzoon.ai.studio/dashboard" in r[0][1]
      and "অর্ডার কনফার্ম" in r[0][1], r)
r = send(payload("order tracking kivabe", wa="8801700000602", name="Rahim"))
check("order tracking not order steps", r and "tawzoon.ai.studio/orders" in r[0][1], r)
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
bot.transcribe_audio=lambda b,m:"ami kaj korte cai"
r = send(payload(mtype="audio", extra={"audio": {"id": "a1","mime_type":"audio/ogg; codecs=opus"}}, wa="8801700000010", name="Rahim"))
check("voice understood work links", r and "tawzoon.ai.studio/download" in r[0][1] and "লিখে" not in r[0][1], r)
bot.transcribe_audio=lambda b,m:""
r = send(payload(mtype="audio", extra={"audio": {"id": "a2"}}, wa="8801700000010", name="Rahim"))
check("voice fail asks resend not write", r and "ভয়েসটা" in r[0][1] and "লিখে" not in r[0][1], r)
# Manik context: quoted photo availability, repeated asks one reply, no pitch
bot.RECENT_IMAGES["8801700000999"]={"bytes":b"fakejpg","mime":"image/jpeg","media_id":"jeans","caption":"","at":time.time(),"answered_at":time.time()}
bot.visual_search_live=lambda b,m:("not_found",None,["jeans"])
r1=send(payload("এটা কি নাই",wa="8801700000999",name="Manik",extra={"context":{"id":"wamid.jeans"}}))
r2=send(payload("এটা আছে নি",wa="8801700000999",name="Manik"))
check("quoted availability one reply no pitch",len(r1)==1 and r2==[] and "download" not in r1[0][1] and "register" not in r1[0][1] and "দেখতে পাই নাই" not in r1[0][1],(r1,r2))
bot.transcribe_audio=lambda b,m:"এটা আছে নি"
r3=send(payload(mtype="audio",extra={"audio":{"id":"a3"}},wa="8801700000999",name="Manik"))
check("voice availability duplicate suppressed",r3==[],r3)

# dedupe
p = payload("hello", wa="8801700000011", name="Rahim")
check("first ok", len(send(p)) == 1)
check("duplicate ignored", len(send(p)) == 0)

# team manual echo pause 10 min, other chat unaffected, resume after expiry
echo = {"object": "whatsapp_business_account", "entry": [{"changes": [{
    "field": "smb_message_echoes", "value": {"message_echoes": [
        {"from": "8801337176925", "to": "8801700000012", "id": "wamid.echo1",
         "type": "text", "text": {"body": "ami nije kotha bolchi"}}]}}]}]}
client.post("/webhook", json=echo)
check("owner pause silent", len(send(payload("hello", wa="8801700000012", name="Rahim"))) == 0)
check("other chat replies", len(send(payload("hello", wa="8801700000013", name="Rahim"))) == 1)
bot.HUMAN_PAUSED["8801700000012"] = time.time() - 1
check("manual resumes after 10 min", len(send(payload("hello", wa="8801700000012", name="Rahim"))) == 1)

# human handoff
r = send(payload("manusher sathe kotha bolbo", wa="8801700000014", name="Rahim"))
check("handoff reply no number", r and "01337176925" not in r[0][1], r)
check("handoff pause", len(send(payload("hello", wa="8801700000014", name="Rahim"))) == 0)
# live-fail phrasing: spaces in "manush er sathe" must still hand off
r = send(payload("manush er sathe kotha bolbo", wa="8801700000603", name="Rahim"))
check("handoff manush er sathe", r and "আপনি অপেক্ষা করুন" in r[0][1]
      and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and "automatic reply বন্ধ" not in r[0][1]
      and "অ্যাডমিন সরাসরি" not in r[0][1]
      and "আমি কথা বলছি" not in r[0][1] and "01337176925" not in r[0][1], r)
check("handoff manush er sathe pause",
      len(send(payload("hello", wa="8801700000603", name="Rahim"))) == 0)
check("handoff other chat unaffected",
      len(send(payload("hello", wa="8801700000604", name="Rahim"))) == 1)
r = send(payload("মানুষের সাথে কথা বলবো", wa="8801700000605", name="Rahim"))
check("handoff bangla", r and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and "01337176925" not in r[0][1], r)
# tumi ki AI: evasive, never reveal AI (unchanged rule)
r = send(payload("tumi ki AI", wa="8801700000606", name="Rahim"))
check("who are you agent not human", r and "TawZoon-এর এজেন্ট" in r[0][1] and "টিমের মানুষ" not in r[0][1]
      and "এআই" not in r[0][1] and "AI" not in r[0][1]
      and "বট" not in r[0][1], r)

# statuses ignored, wrong object ignored
st = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages",
      "value": {"statuses": [{"id": "wamid.x", "status": "read"}]}}]}]}
check("status ignored", len(send(st)) == 0)
check("read/typing marked", len(READ) > 0)

# --- A-to-Z panel knowledge (FAQ fallback path) ---
panel_cases = [
    ("dashboard e ki ki ache", "tawzoon.ai.studio/dashboard"),
    ("order tracking kivabe", "tawzoon.ai.studio/orders"),
    ("cart e profit hisab", "tawzoon.ai.studio/cart"),
    ("income history kothay", "ইনকাম হিস্ট্রি"),
    ("balance koto ache", "tawzoon.ai.studio/dashboard"),
    ("course video kothay", "অ্যাকাউন্ট খোলা"),
    ("campaign video generator", "ভিডিও জেনারেটর"),
    ("notification kivabe dekhbo", "নোটিশ"),
    ("profile edit password", "পাসওয়ার্ড"),
    ("create website shop link", "শপের"),
    ("withdraw kivabe", "উত্তোলনযোগ্য"),
    ("login kivabe korbo", "tawzoon.ai.studio/login"),
    ("referral code kothay", "রেফারেল কোড"),
    ("favourite product kothay", "পছন্দ"),
    ("category ki ki ache", "ক্যাটাগরি"),
    ("all products dekhao", "সব প্রোডাক্ট"),
    ("ki ki product ache", "tawzoon.ai.studio/"),
    ("home page link den", "tawzoon.ai.studio/"),
    ("help support lagbe", "সাপোর্ট"),
]
for i, (q, needle) in enumerate(panel_cases):
    r = send(payload(q, wa=f"88017000002{i:02d}", name="Rahim"))
    check(f"panel {q}", r and needle in r[0][1] and "01337176925" not in r[0][1] and "youtube.com/shorts" not in r[0][1], r)

# hello must not trigger salam; salam only when customer greets first
r = send(payload("hello", wa="8801700000300", name="Rahim"))
check("hello no salam", r and "ওয়ালাইকুম" not in r[0][1], r)

# --- product exact search (live-shaped records, mocked transport) ---
CATALOG = [
    {"nameEn": "Pure Cotton full Sleeve Check Shirt", "nameBn": "Pure Cotton full Sleeve Check Shirt",
     "productCode": "SKU-19772", "sellingPrice": 650, "regularPrice": 765,
     "stockStatus": "in_stock", "sizes": ["M", "L", "XL"], "isActive": True},
    {"nameEn": "Premium Stylish North Face Hoodie", "nameBn": "Premium Stylish North Face Hoodie",
     "productCode": "SKU-32633", "sellingPrice": 800, "regularPrice": 941,
     "stockStatus": "in_stock", "stockQuantity": 50, "sizes": [], "isActive": True},
]
def fake_result(q):
    sku = product_search.extract_sku(q)
    if sku:
        hit = product_search.search_products(q, catalog=CATALOG)
        return ("found", hit) if hit else ("not_found", None)
    hit = product_search.search_products(q, catalog=CATALOG)
    return ("found", hit) if hit else ("not_found", None)
bot.search_live_product_result = fake_result
bot.fetch_catalog = lambda name: [product_search.normalise_product(c) for c in CATALOG]
bot.visual_search_live = lambda b, m=None: ("not_found", None, [])
r = send(payload("Pure Cotton full Sleeve Check Shirt dam koto", wa="8801700000301", name="Rahim"))
check("product name exact+link", r and "Pure Cotton full Sleeve Check Shirt" in r[0][1] and "650" in r[0][1] and "?product=SKU-19772" in r[0][1] and "download" not in r[0][1], r)
r = send(payload("SKU-19772", wa="8801700000302", name="Rahim"))
check("product sku exact", r and "SKU-19772" in r[0][1] and "?product=SKU-19772" in r[0][1], r)
r = send(payload("19772", wa="8801700000307", name="Rahim"))
check("plain digits reply", r and "?product=SKU-19772" in r[0][1], r)
r = send(payload("19772 code er product ta den", wa="8801700000308", name="Rahim"))
check("digits+code reply", r and "?product=SKU-19772" in r[0][1], r)
r = send(payload("https://tawzoon.ai.studio/?product=SKU-32633", wa="8801700000309", name="Rahim"))
check("product link reply", r and "North Face Hoodie" in r[0][1] and "?product=SKU-32633" in r[0][1], r)
r = send(payload("SKU-999999 product ta ache?", wa="8801700000310", name="Rahim"))
check("invalid sku reply", r and "কোনো প্রোডাক্ট পাওয়া যায়নি" in r[0][1] and "download" not in r[0][1], r)
r = send(payload("lal jama kinbo", wa="8801700000303", name="Rahim"))
check("product no-match fallback", r and "tawzoon.ai.studio/" in r[0][1] and "?product=" not in r[0][1], r)
check("fuzzy too-different rejected", product_search.search_products("blue saree", catalog=CATALOG) is None)
check("bangla digit sku", product_search.extract_sku("SKU-২৯৯৬৮") == "29968")
check("extract plain code sentence", product_search.extract_sku("19772 code er product") == "19772")

# image: site visual search exact first; then vision-query fallback
bot.visual_search_live = lambda b, m=None: ("found", product_search.normalise_product(CATALOG[1]), ["SKU-32633"])
r = send(payload(mtype="image", extra={"image": {"id": "m2", "caption": "eta"}}, wa="8801700000304", name="Rahim"))
check("image visual exact match", r and "North Face Hoodie" in r[0][1] and "?product=SKU-32633" in r[0][1] and "download" not in r[0][1], r)
bot.visual_search_live = lambda b, m=None: ("not_found", None, [])
bot.extract_screenshot_product_info = lambda **k: {"kind":"product","sku":"","name":"Pure Cotton Check Shirt","ambiguous":False,"candidates":[]}
r = send(payload(mtype="image", extra={"image": {"id": "m3", "caption": ""}}, wa="8801700000311", name="Rahim"))
check("screenshot similar name never claims", r and "exact প্রোডাক্টটা" in r[0][1] and "পাই নাই" in r[0][1] and "?product=" not in r[0][1], r)
bot.extract_screenshot_product_info = lambda **k: {"kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
r = send(payload(mtype="image", extra={"image": {"id": "m4", "caption": ""}}, wa="8801700000305", name="Rahim"))
check("image no-match fallback", r and "tawzoon.ai.studio/" in r[0][1] and "?product=" not in r[0][1], r)

# products + work: home link first, then work links
r = send(payload("ki ki product ache ami kaj korte chai", wa="8801700000312", name="Tanvir"))
check("products+work home+links", r and r[0][1].count("tawzoon.ai.studio/") >= 1 and "tawzoon.ai.studio/download" in r[0][1] and "tawzoon.ai.studio/register" in r[0][1], r)
# profile: no work links
r = send(payload("profile password change", wa="8801700000313", name="Rahim"))
check("profile no work links", r and "পাসওয়ার্ড" in r[0][1] and "download" not in r[0][1] and "youtube" not in r[0][1], r)

# work intent still gets links, not product fallback
r = send(payload("ami kaj korte cai", wa="8801700000306", name="Tanvir"))
check("work links unchanged", r and r[0][1].count("tawzoon.ai.studio/download") == 1 and "সার্চ আইকনে" not in r[0][1], r)


# --- referral: dashboard/referral section, never onboarding links ---
for i, q in enumerate(["referral", "referral income", "রেফারেল", "referral link den"]):
    r = send(payload(q, wa=f"88017000004{i:02d}", name="Rahim"))
    check(f"referral dashboard {q}", r and "tawzoon.ai.studio/dashboard" in r[0][1]
          and "রেফারেল" in r[0][1] and "download" not in r[0][1]
          and "register" not in r[0][1] and "youtube" not in r[0][1], r)

# --- picture then separate follow-up text uses last picture ---
bot.fetch_image_bytes = lambda mid: (b"denimshirt-" + str(mid).encode(), "image/jpeg")
bot.visual_search_live = lambda b, m=None: ("not_found", None, [])
bot.extract_screenshot_product_info = lambda **k: {"kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
r = send(payload(mtype="image", extra={"image": {"id": "denim1", "caption": ""}},
                 wa="8801700000500", name="Rahim"))
check("picture alone fallback first", r and "?product=" not in r[0][1], r)
# visual search now finds it; follow-up text must search the remembered picture
bot.visual_search_live = lambda b, m=None: (
    ("found", product_search.normalise_product(CATALOG[1]), ["SKU-32633"])
    if b == b"denimshirt-denim1" else ("not_found", None, []))
r = send(payload("ata ase", wa="8801700000500", name="Rahim"))
check("follow-up ata ase no double reply", len(r) == 0, r)
r = send(payload("eta ache?", wa="8801700000500", name="Rahim"))
check("follow-up eta ache identical reply suppressed", len(r) == 0, r)
# no recent picture -> follow-up must not invent a product
r = send(payload("ata ase", wa="8801700000501", name="Rahim"))
check("ata ase no picture no product", not r or "?product=" not in r[0][1], r)
# expired picture is forgotten
bot.RECENT_IMAGES["8801700000500"]["at"] = time.time() - bot.RECENT_IMAGE_TTL - 1
r = send(payload("eta nibo", wa="8801700000500", name="Rahim"))
check("expired picture forgotten", not r or "?product=" not in r[0][1], r)

# --- duplicates: same picture / same text get no second identical reply ---
bot.visual_search_live = lambda b, m=None: ("found", product_search.normalise_product(CATALOG[1]), ["SKU-32633"])
img = lambda mid, wa: payload(mtype="image", extra={"image": {"id": mid, "caption": ""}}, wa=wa, name="Rahim")
check("picture first reply", len(send(img("dup1", "8801700000502"))) == 1)
check("same picture resent answered again", len(send(img("dup1", "8801700000502"))) == 1)
check("same picture other sender replies", len(send(img("dup1", "8801700000503"))) == 1)
check("text first reply", len(send(payload("dashboard link den", wa="8801700000504", name="Rahim"))) == 1)
check("same text again deduped", len(send(payload("dashboard link den", wa="8801700000504", name="Rahim"))) == 0)
check("follow-up repeat deduped", len(send(payload("ata ase", wa="8801700000500", name="Rahim"))) == 0)


# --- strict exact picture rule + selling-price-only + one reply ---
_reply = product_search.format_product_reply(
    dict(product_search.normalise_product(CATALOG[1]), regular_price=941))
check("product reply selling price only", "800" in _reply and "SKU-32633" in _reply
      and "?product=SKU-32633" in _reply and "আগের দাম" not in _reply
      and "941" not in _reply and "765" not in _reply, _reply)

class _Resp:
    status_code = 200
    def __init__(self, payload): self._p = payload
    def json(self): return self._p
_orig_post, _orig_detail = product_search.requests.post, product_search.fetch_product_detail
def _visual(score, exact):
    product_search.requests.post = lambda *a, **k: _Resp(
        {"detectedItem": {"keywords": ["hoodie"]},
         "matchedProducts": [{"product": CATALOG[1], "matchScore": score,
                              "isExactMatch": exact}]})
    return product_search.visual_search_live(b"img", "image/jpeg")
product_search.fetch_product_detail = lambda code: ("found", product_search.normalise_product(CATALOG[1]))
check("low-score similar rejected", _visual(60, False)[0] == "not_found")
check("score 84 similar rejected", _visual(84, False)[0] == "not_found")
check("score >=85 verified found", _visual(90, False)[0] == "found")
product_search.fetch_product_detail = lambda code: ("not_found", None)
check("exact flag but unverified rejected", _visual(99, True)[0] == "not_found")
product_search.requests.post, product_search.fetch_product_detail = _orig_post, _orig_detail

# picture + "ata ase" = ONE reply total, selling price only
bot.fetch_image_bytes = lambda mid: (b"hoodie-" + str(mid).encode(), "image/jpeg")
bot.visual_search_live = lambda b, m=None: ("found", product_search.normalise_product(CATALOG[1]), ["SKU-32633"])
r1 = send(payload(mtype="image", extra={"image": {"id": "one1", "caption": ""}},
                  wa="8801700000600", name="Rahim"))
r2 = send(payload("ata ase", wa="8801700000600", name="Rahim"))
check("picture+ata ase one reply total", len(r1) == 1 and len(r2) == 0, (r1, r2))
check("live product reply no previous price", r1 and "800" in r1[0][1]
      and "আগের দাম" not in r1[0][1] and "941" not in r1[0][1], r1)
# pictured product not in TawZoon: exact-not-found, never another product
bot.visual_search_live = lambda b, m=None: ("not_found", None, ["hoodie"])
bot.extract_screenshot_product_info = lambda **k: {"kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
r = send(payload(mtype="image", extra={"image": {"id": "notin1", "caption": "eta ache?"}},
                 wa="8801700000601", name="Rahim"))
check("not-in-tawzoon picture exact-not-found", r and "পাই নাই" in r[0][1]
      and "?product=" not in r[0][1] and "North Face" not in r[0][1]
      and "tawzoon.ai.studio/" in r[0][1], r)


# --- screenshot understanding (ported): visible SKU/name, ambiguous, app ---
visual_calls=[]
def _visual_nf(b,m=None):
    visual_calls.append(1); return ("not_found",None,["hoodie"])
bot.visual_search_live=_visual_nf
bot.fetch_image_bytes=lambda mid:(b"shot-"+str(mid).encode(),"image/jpeg")
def shot(mid,wa,caption=""):
    bot.RECENT_PRODUCT_REPLIES.clear(); visual_calls.clear()
    return send(payload(mtype="image",extra={"image":{"id":mid,"caption":caption}},wa=wa,name="Rahim"))
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
r=shot("s1","8801700000701","eta ache?")
check("screenshot visible SKU exact no number",r and "SKU-32633" in r[0][1] and "800" in r[0][1] and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1] and "01337176925" not in r[0][1] and not visual_calls,r)
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
r=shot("s2","8801700000702")
check("screenshot visible name exact",r and "SKU-32633" in r[0][1] and "800" in r[0][1] and not visual_calls,r)
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"999999","name":"","ambiguous":False,"candidates":[]}
r=shot("s3","8801700000703")
check("screenshot unknown SKU visual fallback no false claim",r and "?product=" not in r[0][1] and visual_calls,r)
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":True,"candidates":[{"sku":"32633","name":"Premium Stylish North Face Hoodie"},{"sku":"19772","name":"Pure Cotton full Sleeve Check Shirt"}]}
r=shot("s4","8801700000704","dam koto")
check("screenshot ambiguous asks which no number",r and "কোন প্রোডাক্টটা" in r[0][1] and "SKU-32633" in r[0][1] and "SKU-19772" in r[0][1] and "?product=" not in r[0][1] and "01337176925" not in r[0][1] and visual_calls,r)
bot.extract_screenshot_product_info=lambda **k:{"kind":"app_ui","sku":"","name":"","ambiguous":False,"candidates":[],"visible_text":"Dashboard balance"}
bot.get_ai_reply=lambda *a,**k:("এটা ড্যাশবোর্ড স্ক্রিন, এখানে ব্যালেন্স দেখা যাচ্ছে।","mock")
r=shot("s5","8801700000705","eta bujhi na")
check("app screenshot understood no number",r and "ড্যাশবোর্ড" in r[0][1] and "?product=" not in r[0][1] and "01337176925" not in r[0][1],r)
bot.get_ai_reply=_mock_ai_understand
info=ai.parse_screenshot_extraction('```json\n{"kind":"product","sku":"01337176925","name":"Hoodie","ambiguous":false,"candidates":[]}\n```')
check("parser phone not sku",info.get("sku")=="" and info.get("name")=="Hoodie",info)
info=ai.parse_screenshot_extraction('{"kind":"product","sku":"SKU-32633","name":"X","ambiguous":true,"candidates":[{"sku":"32633","name":"A"},{"sku":"19772","name":"B"}]}')
check("parser visible SKU beats ambiguous",info.get("ambiguous") is False and info.get("sku")=="32633",info)
check("parser garbage empty",ai.parse_screenshot_extraction("sorry no")=={},"")

# --- 15 Dec live failures: double reply / silenced new screenshot ---
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"Premium Stylish North Face Hoodie","ambiguous":False,"candidates":[]}
bot.visual_search_live=lambda b,m=None:("found",product_search.normalise_product(CATALOG[1]),[])
r1=shot("d1","8801700000801"); r2=send(payload("ata ase",wa="8801700000801",name="Rahim"))
check("picture+ata ase one reply only",len(r1)==1 and r2==[],(r1,r2))
r3=shot("d2","8801700000801")
check("new screenshot same SKU answered again",len(r3)==1 and "SKU-32633" in r3[0][1],r3)
bot.visual_search_live=lambda b,m=None:("not_found",None,["hoodie"])
bot.extract_screenshot_product_info=lambda **k:{}
r1=shot("d3","8801700000802"); r2=send(payload("ata ase",wa="8801700000802",name="Rahim"))
check("fallback then ata ase no double",len(r1)==1 and r2==[],(r1,r2))
_prod=product_search.normalise_product(CATALOG[1])
bot.fetch_catalog=lambda name:[_prod,dict(_prod,sku="SKU-11111")]
check("duplicate title not claimed by name",bot._strict_name_reply("Premium Stylish North Face Hoodie") is None,"")
bot.fetch_catalog=lambda name:[product_search.normalise_product(c) for c in CATALOG]
import io as _io
from PIL import Image as _Im
_buf=_io.BytesIO(); _Im.new("RGB",(720,1600),(200,30,30)).save(_buf,"PNG")
check("screenshot crop variants",len(product_search._image_variants(_buf.getvalue(),"image/png"))>=2,"")
_buf=_io.BytesIO(); _Im.new("RGB",(800,800),(200,30,30)).save(_buf,"PNG")
check("plain photo no crops",len(product_search._image_variants(_buf.getvalue(),"image/png"))>=1,"")

# --- round 2: band crop + catalog pixel verification ---
_shot=_Im.new("RGB",(720,1600),(0,0,0))
_shot.paste(_Im.new("RGB",(720,720),(180,40,40)),(0,480))
_bands=product_search._content_bands(_shot)
check("content band finds photo",bool(_bands) and abs(_bands[0][0]-0.30)<0.04 and abs(_bands[0][1]-0.75)<0.04,_bands)
_f1=product_search._feature(_Im.new("RGB",(100,100),(180,40,40)))
_f2=product_search._feature(_Im.new("RGB",(100,100),(180,40,40)))
_f3=product_search._feature(_Im.new("RGB",(100,100),(40,40,180)))
check("feature identical mse0",product_search._feature_similarity(_f1,_f2)[0]==0,"")
check("feature different colour mse high",product_search._feature_similarity(_f1,_f3)[0]>0.05,"")
check("normalise keeps images",product_search.normalise_product({"nameEn":"X","productCode":"SKU-1","images":[{"url":"/uploads/a.webp"}]})["images"]==["/uploads/a.webp"],"")


# --- round 3: header strip band, grid quadrant, OCR merge ---
_shot=_Im.new("RGB",(720,1600),(0,0,0))
_shot.paste(_Im.new("RGB",(720,220),(90,90,90)),(0,170))
_shot.paste(_Im.new("RGB",(720,980),(180,40,40)),(0,480))
_bands=product_search._content_bands(_shot)
check("largest band first not header strip",bool(_bands) and _bands[0][1]-_bands[0][0]>0.5,_bands)
check("quadrant crops present",len(product_search._screenshot_crops(_shot))>=9,"")
check("ocr merge unique candidate sku",ai._merge_ocr([{"candidates":[{"sku":"34696","name":"A"},{"sku":"34696","name":"B"}]}]).get("sku")=="34696","")
check("ocr merge sku wins",ai._merge_ocr([{"name":"X"},{"sku":"34375"}]).get("sku")=="34375","")
_buf=_io.BytesIO(); _Im.new("RGB",(720,1600),(200,30,30)).save(_buf,"JPEG")
check("ocr text band variants",len(ai._ocr_image_variants(_buf.getvalue(),"image/jpeg"))==3,"")
# grid ambiguous but one visible SKU -> claim, never ask/not-found
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"","name":"","ambiguous":True,"candidates":[{"sku":"32633","name":"A"},{"sku":"32633","name":"B"}]}
r=shot("g1","8801700000901","ata ase")
check("grid unique visible SKU claimed",r and "SKU-32633" in r[0][1] and "কোন প্রোডাক্টটা" not in r[0][1],r)
# category scan claims when visual API empty (mocked candidates)
_orig_once,_orig_cand,_orig_verify,_orig_detail=(product_search._visual_once,product_search._catalog_candidates,product_search._verify_by_catalog_images,product_search.fetch_product_detail)
_prod2=product_search.normalise_product(CATALOG[1])
product_search._visual_once=lambda b,m:("ok",[],[])
product_search._catalog_candidates=lambda kw,skus:[_prod2] if kw==["hoodie"] else []
product_search._verify_by_catalog_images=lambda im,cands,prio:[(0.004,0.95,_prod2)]
product_search.fetch_product_detail=lambda code:("found",_prod2)
_st,_p,_kw=product_search.visual_search_live(_buf.getvalue(),"image/jpeg")
check("category scan claims visual-empty",_st=="found" and _p["sku"]=="SKU-32633",(_st,_p))
product_search._verify_by_catalog_images=lambda im,cands,prio:[(0.05,0.1,_prod2)]
_st,_p,_kw=product_search.visual_search_live(_buf.getvalue(),"image/jpeg")
check("category scan absent not claimed",_st=="not_found" and _p is None,(_st,_p))
product_search._visual_once,_orig_cand2= _orig_once,None
product_search._catalog_candidates,_orig_cand=_orig_cand,None
product_search._verify_by_catalog_images=_orig_verify
product_search.fetch_product_detail=_orig_detail



# --- round 3 caption race: text first, image late -> single ---
import threading as _th
bot.FOLLOWUP_WAIT_SECONDS=6
bot.extract_screenshot_product_info=lambda **k:{"kind":"product","sku":"32633","name":"","ambiguous":False,"candidates":[]}
bot.RECENT_IMAGES.clear(); bot.RECENT_TRIGGERS.clear()
_before=len(SENT)
_t=_th.Thread(target=lambda: send(payload("ata ase",wa="8801700009101",name="Rahim"))); _t.start()
time.sleep(1.5); r_img=shot("race1","8801700009101"); _t.join()
check("caption text before image single exact",len(SENT)-_before==1 and "SKU-32633" in SENT[-1][1],SENT[_before:])
bot.FOLLOWUP_WAIT_SECONDS=1
bot.RECENT_IMAGES.clear(); bot.RECENT_TRIGGERS.clear()
r=send(payload("ata ase",wa="8801700009102",name="Rahim"))
check("followup no image asks photo no pitch",r and "ছবি, নাম বা কোডটা পাঠাবেন" in r[0][1] and "https://tawzoon.ai.studio/" in r[0][1] and "download" not in r[0][1] and "01337176925" not in r[0][1],r)
bot.FOLLOWUP_WAIT_SECONDS=40

# full-context: AI receives earlier turns + recent photo note
_ctx=[]
bot.get_ai_reply=lambda *a,**k:(_ctx.append(k.get("context","")) or ("ঠিক আছে, দেখে জানাচ্ছি।","mock"))
send(payload("jeans pant ta lagbe",wa="8801700000777",name="Manik"))
send(payload("oita ki hobe",wa="8801700000777",name="Manik"))
check("context passed to AI",any("jeans pant ta lagbe" in c for c in _ctx),_ctx)
bot.get_ai_reply=_mock_ai_understand


# --- reply quality: understand first, answer exactly that ---
import inspect as _ins
check("prompt silent reasoning no pitch",
      "SILENTLY UNDERSTAND" in ai.SYSTEM_PROMPT
      and "No pitch" in ai.SYSTEM_PROMPT
      and "indirect hint" not in ai.SYSTEM_PROMPT, "")
check("temperature lowered", _ins.signature(ai._ask_gemini).parameters["temperature"].default == 0.25, "")
check("validate pitch rejected unasked",
      not ai.validate_reply("রিসেলিং করে আয় করতে পারবেন।", "order ta ashe nai", ""), "")
check("validate pitch allowed when work raised",
      ai.validate_reply("রিসেলিং করে আয় করতে পারবেন।", "kaj korte chai", ""), "")
check("validate generic nonanswer rejected",
      not ai.validate_reply("দুঃখিত, বুঝতে পারলাম না, লিখে পাঠান।", "eta ki", ""), "")
check("validate ai link rejected",
      not ai.validate_reply("এখানে যান https://tawzoon.ai.studio/download", "kaj chai", ""), "")
check("validate repeat previous rejected",
      not ai.validate_reply("আপনার অর্ডারটা দেখে জানাচ্ছি, একটু অপেক্ষা করুন।",
          "tarpor", "business: আপনার অর্ডারটা দেখে জানাচ্ছি, একটু অপেক্ষা করুন।"), "")
check("word boundary okhane not thanks",
      bot.detect_intent("okhane ki ache") != "thanks"
      and bot.detect_intent("this ta ki") != "greeting", bot.detect_intent("okhane ki ache"))
_ai_calls = []
def _mock_ai(answer):
    def f(msg, *a, **k):
        _ai_calls.append((msg, k.get("context", "")))
        return (answer, "mock")
    return f
bot.RECENT_TRIGGERS.clear()
bot.get_ai_reply = _mock_ai("অর্ডারটা কেন আসে নাই দেখছি, অর্ডার নাম্বারটা দিবেন?")
r = send(payload("hello, amar order ta ekhono ashe nai", wa="8801700005001", name="Rahim"))
check("greeting+question answered not pitch",
      r and "অর্ডার নাম্বার" in r[0][1] and "রিসেলিং কাজ সম্পর্কে" not in r[0][1], r)
r = send(payload("assalamu alaikum, order ta kobe ashbe bolen to", wa="8801700005002", name="Rahim"))
check("salam+question both answered",
      r and r[0][1].startswith("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ")
      and "অর্ডার নাম্বার" in r[0][1], r)
bot.get_ai_reply = _mock_ai("ব্যালেন্স কম দেখানোর কারণটা দেখছি, স্ক্রিনশটটা দিবেন?")
r = send(payload("na bhai kaj na, dashboard e balance kom dekhacche keno", wa="8801700005003", name="Rahim"))
check("correction answered, section link only",
      r and "স্ক্রিনশট" in r[0][1] and "tawzoon.ai.studio/dashboard" in r[0][1]
      and "download" not in r[0][1], r)
bot.get_ai_reply = _mock_ai("বাসায় বসেই শুরু করতে পারবেন, প্রথমে অ্যাকাউন্টটা খুলুন।")
r = send(payload("bashay boshe income korte chai, kivabe shuru korbo", wa="8801700005004", name="Rahim"))
check("work varied phrasing links once",
      r and r[0][1].count("tawzoon.ai.studio/download") == 1
      and r[0][1].count("tawzoon.ai.studio/register") == 1, r)
bot.get_ai_reply = _mock_ai("অ্যাকাউন্ট খোলার ধাপটা সহজ, তথ্যগুলো দিয়ে এগিয়ে যান।")
r = send(payload("account khulte giye atkay gesi, bujhtesi na", wa="8801700005005", name="Rahim"))
check("registration ai + exact links",
      r and "tawzoon.ai.studio/register" in r[0][1]
      and "youtube.com/shorts" in r[0][1], r)
bot.get_ai_reply = _mock_ai("কাস্টমার না নিলে ওই প্রোডাক্টের ডেলিভারি চার্জটা আপনাকেই বহন করতে হবে।")
r = send(payload("customer product na nile ki hobe", wa="8801700005006", name="Rahim"))
check("customer refusal not info form",
      r and "ডেলিভারি চার্জ" in r[0][1] and "মোবাইল নাম্বার:" not in r[0][1], r)
bot.get_ai_reply = _mock_ai("প্রোডাক্টটা কেন পান নাই দেখছি, কোন প্রোডাক্টটা বলবেন?")
r = send(payload("product ta pai nai ekhono", wa="8801700005007", name="Rahim"))
check("pai nai product not link resend",
      r and "আবার পাঠিয়ে দিচ্ছি" not in r[0][1] and "download" not in r[0][1], r)
r = send(payload("malik er sathe kotha bolbo", wa="8801700005008", name="Rahim"))
check("malik talk is handoff not owner name",
      r and "শা আলী" not in r[0][1] and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1], r)
bot.get_ai_reply = _mock_ai("কাজটা এখান থেকেই শুরু করতে পারবেন।")
r = send(payload("office e giye kaj korte chai", wa="8801700005009", name="Rahim"))
check("office mention not office-only answer",
      r and "মোহাম্মদপুর" not in r[0][1] and "download" in r[0][1], r)
bot.get_ai_reply = _mock_ai("ঠিক আছে, দেখে জানাচ্ছি।")
_ai_calls.clear()
send(payload("jeans pant tar dam jante chaisilam", wa="8801700005010", name="Rahim"))
send(payload("oita ki hobe", wa="8801700005010", name="Rahim"))
check("context previous only, latest separate",
      _ai_calls and "jeans pant" in _ai_calls[-1][1]
      and "oita ki hobe" not in _ai_calls[-1][1], _ai_calls)
bot.transcribe_audio = lambda b, m: "salam, amar order ta ekhono ashe nai keno"
bot.get_ai_reply = _mock_ai("অর্ডারটা দেরি হওয়ার কারণ দেখছি, নাম্বারটা দিবেন?")
r = send(payload(mtype="audio", extra={"audio": {"id": "vq1"}}, wa="8801700005011", name="Rahim"))
check("voice question understood and answered",
      r and "ওয়ালাইকুমুস সালাম" in r[0][1] and "নাম্বারটা" in r[0][1]
      and "রিসেলিং কাজ সম্পর্কে" not in r[0][1], r)
bot.get_ai_reply = _mock_ai_understand
r = send(payload("ok", wa="8801700005012", name="Rahim"))
check("pure ack short no pitch", r and "রিসেলিং" not in r[0][1] and "download" not in r[0][1], r)
r = send(payload("delivery niye problem, order ta ashe nai", wa="8801700005013", name="Rahim"))
check("problem not emergency handoff fallback",
      r and "টিম থেকে একজন" not in r[0][1], r)

# --- voice transcription regression (15 Dec live: 3 voices, same
# resend SMS; default model change killed transcription) ---
import os as _os
_os.environ["GEMINI_API_KEY"]="test-gemini-key"
_os.environ.pop("GROQ_API_KEY",None); _os.environ.pop("GROQ_API_KEY_2",None)
_calls=[]
def _fake_gemini(key,model,*a,**k):
    _calls.append(model)
    return "ami hoodie kinte chai" if model=="gemini-3.8-flash" else None
_orig_gemini=ai._ask_gemini; ai._ask_gemini=_fake_gemini
_t=ai.transcribe_audio(b"OggSfakeopus","audio/ogg; codecs=opus")
check("transcribe falls through failing models",_t=="ami hoodie kinte chai" and "gemini-3.5-flash-lite" in _calls and "gemini-2.0-flash" not in _calls,(_t,_calls))
ai._ask_gemini=lambda *a,**k: None
check("transcribe all fail returns empty",ai.transcribe_audio(b"OggSx","audio/ogg")=="")
check("mime sniff mp4 beats octet-stream",ai._sniff_audio_mime(b"\x00\x00\x00\x18ftypmp42","application/octet-stream")=="audio/mp4")
check("mime sniff ogg",ai._sniff_audio_mime(b"OggSxx","audio/opus")=="audio/ogg")
ai._ask_gemini=_orig_gemini
_os.environ["GROQ_API_KEY"]="test-groq-key"
class _R:
    status_code=200
    def json(self): return {"text":"customer ferot dile ki hobe"}
_orig_post=ai.requests.post; ai.requests.post=lambda *a,**k:_R()
check("groq whisper used when key exists",ai.transcribe_audio(b"OggSx","audio/ogg")=="customer ferot dile ki hobe")
ai.requests.post=_orig_post; _os.environ.pop("GROQ_API_KEY",None)

# parallel race: slow failing model must not delay fast success
import time as _time
def _slow_gemini(key,model,*a,**k):
    if model=="gemini-3.5-flash-lite": _time.sleep(3); return None
    return "fast transcript" if model=="gemini-3.8-flash" else None
ai._ask_gemini=_slow_gemini
_t0=_time.time(); _t=ai.transcribe_audio(b"OggSxx","audio/ogg")
check("transcribe parallel race fast",_t=="fast transcript" and _time.time()-_t0<2,(_t,_time.time()-_t0))
ai._ask_gemini=_orig_gemini
# voice fail: 1st resend, 2nd varied+handoff, 3rd human has it
bot.transcribe_audio=lambda b,m:""
_r=[send(payload(mtype="audio",extra={"audio":{"id":f"vf{i}"}},wa="8801700007777",name="Rahim")) for i in range(3)]
check("voice fail 1st+2nd varied, 3rd silent",sum(len(x) for x in _r)==2 and _r[0][0][1]!=_r[1][0][1] and "৩০ মিনিটের মধ্যে কেউ এসে" in _r[1][0][1],_r)
# hoodie category price: ask which, no generic picture template
bot.search_live_product_result=lambda t:("not_found",None)
r=send(payload("ami ekta hoodie kinte chai dam koto hobe",wa="8801700007778",name="Rahim"))
check("hoodie price asks which hoodie",r and "কোন হুডিটা" in r[0][1] and "সার্চ আইকনে" not in r[0][1],r)
# customer return: specific known fact, no generic clarification
bot.get_ai_reply=_mock_ai_understand
r=send(payload("customer product ferot dile ki hobe",wa="8801700007779",name="Rahim"))
check("return specific delivery charge",r and "ডেলিভারি চার্জটা আপনাকে বহন" in r[0][1] and "পরিষ্কার করে বলবেন" not in r[0][1],r)


# short negative/frustration sequence: varied, never same clarify
_seq=[send(payload(w,wa="8801700008801",name="Rahim")) for w in ("kisu","na","faltu","jotosob","khub baje service")]
_texts=[x[0][1] for x in _seq if x]
check("frustration sequence 5 varied no generic clarify",
      len(_texts)==5 and len(set(_texts))==5 and
      all("পরিষ্কার করে বলবেন" not in t and "01337176925" not in t for t in _texts),_seq)
check("frustration first asks specific once",
      "কোন বিষয়টা" in _texts[0] and
      sum("কোন বিষয়টা" in t for t in _texts)==1,_texts)
send(payload("ami ekta hoodie kinte chai dam koto hobe",wa="8801700008802",name="Rahim"))
r=send(payload("faltu",wa="8801700008802",name="Rahim"))
check("frustration context product-specific",r and "কোন প্রোডাক্টটা" in r[0][1],r)
check("ai generic clarify rejected",not ai.validate_reply("কথাটা আরেকটু পরিষ্কার করে বলবেন? কোন বিষয়ে জানতে চাচ্ছেন?","kisu",""),"")


# --- brain/memory + link-first-ask + sorry (15 Dec ~16:55) ---
bot.get_ai_reply=_mock_ai_understand
bot.search_live_product_result=lambda t:("not_found",None)
# (1) office + work combined: BOTH answers, no pitch links dump
r=send(payload("apnader office kothay, ekhane ki kaj koren",wa="8801700009101",name="Rahim"))
check("office+work both answered",r and "মোহাম্মদপুর, ঢাকা, বাংলাদেশ" in r[0][1]
      and "রিসেলিং" in r[0][1] and "রেফারেন্স" in r[0][1]
      and "download" not in r[0][1],r)
r=send(payload("আপনাদের অফিস কোথায়, এখানে কি কাজ করেন",wa="8801700009122",name="Rahim"))
check("office+work bangla both",r and "মোহাম্মদপুর" in r[0][1] and "রিসেলিং" in r[0][1],r)
# (2) product ache, no picture: ask picture/name/code FIRST + home link given
r=send(payload("ei product ta ache?",wa="8801700009103",name="Rahim"))
check("product ache no photo asks first + home link",r
      and "ছবি, নাম বা কোডটা পাঠাবেন" in r[0][1]
      and "https://tawzoon.ai.studio/" in r[0][1]
      and "?product=SKU-" not in r[0][1] and "01337176925" not in r[0][1],r)
r=send(payload("product ache?",wa="8801700009104",name="Rahim"))
check("product ache bare asks first",r and "ছবি, নাম বা কোডটা পাঠাবেন" in r[0][1]
      and "tawzoon.ai.studio/" in r[0][1],r)
# (3) hoodie dam: ask which + home link option (not link alone)
r=send(payload("hoodie dam koto",wa="8801700009105",name="Rahim"))
check("hoodie dam ask which + home",r and "কোন হুডিটা" in r[0][1]
      and "ছবি, নাম বা কোডটা" in r[0][1]
      and "https://tawzoon.ai.studio/" in r[0][1],r)
# (4) correction: sorry specific + corrected ask, no pitch/links
r=send(payload("na bhai kaj na, product er dam jante chaisilam",wa="8801700009106",name="Rahim"))
check("correction sorry + product ask no pitch",r and "দুঃখিত" in r[0][1]
      and "ছবি, নাম বা কোডটা পাঠাবেন" in r[0][1]
      and "download" not in r[0][1] and "রিসেলিং করে আয়" not in r[0][1],r)
r=send(payload("tumi bhul bujhso, ami office kothay bolsi",wa="8801700009107",name="Rahim"))
check("bhul bujhso sorry + office",r and "দুঃখিত, আমি ভুল বুঝেছিলাম" in r[0][1]
      and "মোহাম্মদপুর" in r[0][1],r)
check("ai correction without sorry rejected",
      not ai.validate_reply("কোন প্রোডাক্টটার দাম জানতে চান?","tumi bhul bujhso product dam",""),"")
check("ai office+work partial rejected",
      not ai.validate_reply("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।",
                            "office kothay ekhane ki kaj koren",""),"")
# (5) frustration: sorry specific, varied, never repeat clarify
_seq=[send(payload(w,wa="8801700009108",name="Rahim")) for w in ("faltu","baje service","jotosob")]
_texts=[x[0][1] for x in _seq if x]
check("frustration sorry + varied no clarify",len(_texts)==3
      and len(set(_texts))==3 and "দুঃখিত" in _texts[0]
      and all("পরিষ্কার করে বলবেন" not in t for t in _texts),_seq)
# (6) greeting/salam + question, AI down: topic answer, no pitch
r=send(payload("hello, amar order ta kobe ashbe",wa="8801700009109",name="Rahim"))
check("greeting+question fallback topic",r and "অর্ডারটার নাম্বার" in r[0][1]
      and "রিসেলিং কাজ সম্পর্কে" not in r[0][1],r)
r=send(payload("assalamu alaikum, office kothay ekhane ki kaj koren",wa="8801700009110",name="Rahim"))
check("salam+office+work all answered",r
      and r[0][1].startswith("ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ")
      and "মোহাম্মদপুর" in r[0][1] and "রিসেলিং" in r[0][1],r)
# (7) recent photo + availability: searches photo, never asks again
bot.visual_search_live=lambda b,m:("not_found",None,[])
send(payload(mtype="image",extra={"image":{"id":"ph1","caption":""}},wa="8801700009111",name="Rahim"))
r=send(payload("eta ache ni",wa="8801700009111",name="Rahim",
               extra={"context":{"id":"wamid.quoted1"}}))
check("quoted/recent photo searched not re-asked",r
      and "ছবি, নাম বা কোডটা পাঠাবেন" not in r[0][1]
      and "01337176925" not in r[0][1],r)
# (8) add_respect keeps sorry + second answer (no truncation/eating)
_long=("দুঃখিত স্যার, আমি ভুল বুঝেছিলাম। আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ। "
       "এখানে রিসেলিংয়ের কাজ হয়। রেফারেন্স ইনকামও আছে। "
       "আর কিছু জানতে চাইলে বলবেন।")
_out=bot.add_respect(_long,"Rahim")
check("add_respect keeps sorry+all sentences","দুঃখিত" in _out
      and "রেফারেন্স ইনকামও আছে" in _out and "আর কিছু জানতে" in _out,_out)
# memory summary: topic + correction remembered in context
bot._remember("8801700009112","customer","hoodie tar dam koto")
bot._remember("8801700009112","customer","na bhai kaj na product dam")
_ctx=bot._context_text("8801700009112")
check("topic/correction memory summary","memory summary" in _ctx
      and "product/price" in _ctx and "corrected" in _ctx,_ctx)
# transcription: consensus/longest meaningful beats fast wrong; garbled rejected
check("transcript garbled rejected",ai._transcript_quality("### ### ###")==0
      and ai._transcript_quality("thanks for watching")==0,"")
_pick,_win=ai._pick_transcript([("Gemini#1/gemini-3.5-flash-lite","office",0.2),
    ("GroqWhisper/GROQ_API_KEY","apnader office kothay ekhane ki kaj koren",0.9),
    ("Gemini#2/gemini-3.8-flash","office kothay kaj koren",1.0)])
check("transcript consensus picks full correct",
      _pick=="apnader office kothay ekhane ki kaj koren",(_pick,_win))
_os.environ["GEMINI_API_KEY"]="test-gemini-key"
_os.environ.pop("GROQ_API_KEY",None); _os.environ.pop("GROQ_API_KEY_2",None)
def _race_gemini(key,model,*a,**k):
    if model=="gemini-3.5-flash-lite": return "office"
    if model=="gemini-3.8-flash":
        _time.sleep(0.4); return "apnader office kothay ekhane ki kaj koren"
    return None
ai._ask_gemini=_race_gemini
_t=ai.transcribe_audio(b"OggSxx","audio/ogg")
check("transcribe grace consensus not first-success",
      _t=="apnader office kothay ekhane ki kaj koren",_t)
ai._ask_gemini=_orig_gemini

# --- voice fail regression 15 Dec: plausible short/repetitive
# Bangla/Banglish transcripts must NEVER be rejected to fail SMS
check("transcript repetitive office plausible",
      ai._transcript_quality("office kothay office kothay")>0
      and ai._transcript_quality("অফিস কোথায় অফিস কোথায়")>0
      and ai._transcript_quality("product ta ache product ta ache")>0,"")
check("transcript short plausible",
      ai._transcript_quality("office kothay")>0
      and ai._transcript_quality("dam koto")>0,"")
_pick,_win=ai._pick_transcript([("Gemini#1/x","office kothay office kothay",0.3)])
check("pick repetitive transcript not fail",
      _pick=="office kothay office kothay",(_pick,_win))
_pick,_win=ai._pick_transcript([("Gemini#1/x","### office ###",0.3)])
check("pick low-quality fallback not fail",_pick=="### office ###",(_pick,_win))
check("transcript truly gibberish rejected",
      ai._transcript_quality("### ###")==0
      and ai._pick_transcript([("G/x","### ###",0.1)])[0]=="","")
# double reply regression: same availability text twice -> ONE
_r1=send(payload("product ta ache?",wa="8801700009201",name="Rahim"))
_r2=send(payload("product ta ache?",wa="8801700009201",name="Rahim"))
check("product ache double suppressed one correct reply",
      len(_r1)==1 and _r2==[]
      and "ছবি, নাম বা কোডটা পাঠাবেন" in _r1[0][1]
      and "আর কিছু জানতে চাইলে" not in _r1[0][1],(_r1,_r2))


# --- varied address 15 Dec 17:20: no fixed হ্যালো স্যার every reply
_seq=[]
for _txt in ("hello","office kothay","dashboard link den",
             "order tracking kivabe","balance koto ache",
             "courses kothay pabo"):
    _r=send(payload(_txt,wa="8801700009301",name="Rahim"))
    if _r: _seq.append(_r[0][1])
check("address sequence not all hello sir",
      len(_seq)>=5 and "স্বাগতম" not in _seq[0]
      and "রিসেলিং" not in _seq[0]
      and sum(x.startswith("হ্যালো স্যার") for x in _seq)==0
      and any(x.startswith("জি স্যার") for x in _seq)
      and any("স্যার" not in x for x in _seq),_seq)
_direct=[bot.add_respect("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।","Rahim",
        sender="addr-direct",context="business: ager reply",
        customer_text="office kothay") for _ in range(5)]
check("address varied forms incl end and none",
      _direct[0].startswith("জি স্যার")
      and "স্যার" not in _direct[1]
      and _direct[2].startswith("হ্যাঁ স্যার")
      and _direct[3].rstrip().endswith("স্যার।")
      and "স্যার" not in _direct[4]
      and not any(x.startswith("হ্যালো") for x in _direct),_direct)
_fem=[bot.add_respect("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশ।","Sadia",
        sender="addr-female",context="business: ager reply",
        customer_text="office kothay") for _ in range(5)]
check("address female maam varied no sir",
      _fem[0].startswith("জি ম্যাম") and _fem[2].startswith("হ্যাঁ ম্যাম")
      and _fem[3].rstrip().endswith("ম্যাম।")
      and not any("স্যার" in x or x.startswith("হ্যালো") for x in _fem),_fem)
check("ai hello sir/welcome pitch rejected always",
      not ai.validate_reply("হ্যালো স্যার, অফিস মোহাম্মদপুর।",
          "office kothay","business: ager reply")
      and not ai.validate_reply("হ্যালো স্যার, বলুন।","hi","")
      and not ai.validate_reply("TawZoon-এ স্বাগতম। রিসেলিং কাজ সম্পর্কে জানতে চাচ্ছেন?","hello","")
      and ai.validate_reply("জি স্যার, বলুন, শুনছি।","hi","")
      and ai.validate_reply("জি স্যার, অফিস মোহাম্মদপুর।",
          "office kothay","business: ager reply"),"")
_prod=[bot.add_respect("প্রোডাক্টটা পেয়েছি: Hoodie, কোড: SKU-34375। দাম: 780 টাকা।\nhttps://tawzoon.ai.studio/?product=SKU-34375",
        "Rahim",sender="addr-prod",context="business: x",
        customer_text="ata ase") for _ in range(3)]
check("exact product address varied no fixed hello",
      not any(x.startswith("হ্যালো স্যার") for x in _prod)
      and all("SKU-34375" in x and "780" in x for x in _prod),_prod)

# --- A-Z: office voice variants / outside / scolding (15 Dec
# 17:25: follow every word, no pitch hijack, no saved repeats) ---
bot.get_ai_reply=_mock_ai_understand
_office_variants=[
 "apnader office ta koi, apnara ki kaj koren ekhane",
 "office kothay ar ekhane ki kaj koren",
 "আপনাদের অফিস কোথায়, ওখানে কি কাজ হয়",
 "apnader office e ki kaj hoy",
 "office er address ki, apnara ki koren",
 "অফিসটা কোন জায়গায়, এখানে কী কাজ করেন",
]
for _i,_txt in enumerate(_office_variants):
    r=send(payload(_txt,wa=f"8801700010{_i:03d}",name="Rahim"))
    check(f"office variant {_i} both no pitch",r
          and "মোহাম্মদপুর" in r[0][1] and "রিসেলিং" in r[0][1]
          and "download" not in r[0][1] and "register" not in r[0][1]
          and "youtube.com/shorts" not in r[0][1],r)
# repeat office ask: wording varies, never same saved line
_r1=send(payload("apnader office kothay, ekhane ki kaj koren",wa="8801700010100",name="Rahim"))
_r2=send(payload("office ta koi, ki kaj koren apnara",wa="8801700010100",name="Rahim"))
check("office repeat wording varied",_r1 and _r2
      and _r1[0][1]!=_r2[0][1]
      and "মোহাম্মদপুর" in _r2[0][1],(_r1,_r2))
# outside topic: honest, in-topic, no pitch/invented live fact
r=send(payload("ajke weather kemon hobe, brishti hobe naki",wa="8801700010200",name="Rahim"))
check("outside weather honest no pitch",r and "আবহাওয়া" in r[0][1]
      and "নাই" in r[0][1] and "রিসেলিং" not in r[0][1]
      and "download" not in r[0][1],r)
r=send(payload("ajke khela ki hobe, bangladesh jitbe naki",wa="8801700010201",name="Rahim"))
check("outside khela honest no pitch",r and "খেলা" in r[0][1]
      and "ভুল স্কোর" in r[0][1] and "রিসেলিং" not in r[0][1]
      and "download" not in r[0][1],r)
check("ai pitch rejected on outside topic",
      not ai.validate_reply("রিসেলিং করে আয় করতে পারবেন।",
          "ajke weather kemon","customer: kaj korte chai"),"")
check("ai pitch rejected on office ask",
      not ai.validate_reply("রিসেলিং করে আয় করতে পারবেন, অ্যাপটা ডাউনলোড করুন।",
          "office kothay ki kaj koren",""),"")
# scolding: specific sorry, correct, no pitch/repeat clarify
r=send(payload("tumi vul reply diso, faltu service",wa="8801700010300",name="Rahim"))
check("scolding sorry specific no pitch",r and "দুঃখিত" in r[0][1]
      and "ভুল রিপ্লাই" in r[0][1] and "download" not in r[0][1]
      and "রিসেলিং করে আয়" not in r[0][1]
      and "পরিষ্কার করে বলবেন" not in r[0][1],r)
r=send(payload("tumi vul reply diso, ami office kothay bolsilam",wa="8801700010301",name="Rahim"))
check("scolding + office corrected",r and "দুঃখিত" in r[0][1]
      and "মোহাম্মদপুর" in r[0][1] and "download" not in r[0][1],r)
check("ai scolding without sorry rejected",
      not ai.validate_reply("কোন বিষয়টা জানতে চান?",
          "tumi vul reply diso, faltu service",""),"")
# explicit join/start still gets links exactly once
r=send(payload("ami join korte chai, kivabe shuru korbo",wa="8801700010400",name="Rahim"))
check("explicit join links once",r
      and r[0][1].count("tawzoon.ai.studio/download")==1
      and r[0][1].count("tawzoon.ai.studio/register")==1
      and "youtube.com/shorts" in r[0][1],r)
r=send(payload("office e giye kaj korte chai",wa="8801700010401",name="Rahim"))
check("office join explicit still links",r
      and "tawzoon.ai.studio/download" in r[0][1],r)

# --- picture speed: safe parallel/early-exit, exact rules unchanged ---
import glob as _glob
_shots=sorted(_glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","messenger-bot","test-assets","Screenshot_*.png")))
if len(_shots)==7:
    _ok=all(len(product_search._image_variants(open(f,"rb").read(),"image/png"))>=2
            and len(product_search._screenshot_crops(_Im.open(f).convert("RGB")))>=9 for f in _shots)
    check("7 screenshots variants/crops simulated",_ok,len(_shots))
_abs=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","messenger-bot","test-assets","absent-drone.jpg")
if os.path.exists(_abs):
    _aim=_Im.open(_abs).convert("RGB")
    check("absent image crops no claim path",len(product_search._crop_feats(_aim))>=5,"")
    check("crop feats cached same object",product_search._crop_feats(_aim) is product_search._crop_feats(_aim),"")
# catalog candidates: parallel fetches, insertion order preserved
_orig_get,_orig_cat=product_search._get_json,product_search.fetch_catalog
def _slow_get(url,timeout=15):
    time.sleep(0.3); sku=url.rsplit("/",1)[-1]
    return 200,{"nameEn":"P "+sku,"productCode":sku,"price":100,"images":[]}
product_search._get_json=_slow_get
product_search.fetch_catalog=lambda term:(time.sleep(0.3),[])[1]
_t0=time.time(); _cands=product_search._catalog_candidates(["hoodie"],["SKU-1","SKU-2","SKU-3","SKU-4"]); _el=time.time()-_t0
check("catalog candidates parallel order kept",[c["sku"] for c in _cands]==["SKU-1","SKU-2","SKU-3","SKU-4"] and _el<0.9,(_el,_cands))
product_search._get_json,_orig_get2=_orig_get,None; product_search.fetch_catalog=_orig_cat
# OCR early exit on first visible SKU, slow slots do not block
_orig_slots,_orig_ask=ai.provider_slots,ai._ask_gemini
ai.provider_slots=lambda:[(f"Gemini#{i}","gemini",f"k{i}","","m") for i in range(1,5)]
def _ask(key,*a,**k):
    if key!="k1": time.sleep(2)
    return '{"kind":"product","sku":"34375","name":"","ambiguous":false,"candidates":[]}'
ai._ask_gemini=_ask
_t0=time.time(); _info=ai.extract_screenshot_product_info(image_bytes=_buf.getvalue(),image_mime="image/jpeg",caption="ata ase"); _el=time.time()-_t0
check("ocr early sku exit fast",_info.get("sku")=="34375" and _el<1.5,(_el,_info))
ai.provider_slots,ai._ask_gemini=_orig_slots,_orig_ask


# --- short messy Banglish follow-ups (Sha Ali live 18:16) ---
_wa="8801700010500"
send(payload("hoodie kinte chai dam koto",wa=_wa,name="Rahim"))
_seq={}
for _t in ("hi","k apny","bujlam na","many ki.","assa bujsi akhone ki hoy"):
    _r=send(payload(_t,wa=_wa,name="Rahim")); _seq[_t]=_r[0][1] if _r else ""
check("mid-conv hi short no pitch",_seq["hi"] and len(_seq["hi"])<60
      and "স্বাগতম" not in _seq["hi"] and "রিসেলিং" not in _seq["hi"]
      and "download" not in _seq["hi"],_seq)
check("k apny identity agent short","TawZoon-এর এজেন্ট" in _seq["k apny"] and "টিমের মানুষ" not in _seq["k apny"]
      and "কোন প্রোডাক্ট" not in _seq["k apny"] and len(_seq["k apny"])<90,_seq)
check("bujlam na explains previous","সহজ করে" in _seq["bujlam na"]
      and "জোর করব না" not in _seq["bujlam na"]
      and "কোন অংশটা" in _seq["bujlam na"],_seq)
check("many ki explains meaning",_seq["many ki."].find("মানে")>=0
      and "বাড়তি কথা" not in _seq["many ki."],_seq)
check("assa bujsi akhone ki hoy next step","এখন" in _seq["assa bujsi akhone ki hoy"]
      and ("ছবি" in _seq["assa bujsi akhone ki hoy"]
           or "সাইজ" in _seq["assa bujsi akhone ki hoy"])
      and "আমি আছি" not in _seq["assa bujsi akhone ki hoy"],_seq)
check("messy sequence all short varied",len(set(_seq.values()))==5
      and all(len(v)<180 for v in _seq.values()),_seq)
# variants, context-aware
_ctx="customer: hoodie dam koto\nbusiness: হুডির দাম ডিজাইন অনুযায়ী আলাদা হয়। কোন হুডিটা নিতে চান?"
check("variant ke apni agent", "TawZoon-এর এজেন্ট" in bot.build_reply("ke apni",context=_ctx),"")
check("variant bujhi nai product explain",
      "কোন প্রোডাক্টটা" in bot.build_reply("bujhi nai",context=_ctx),"")
check("variant mane ki", bot.build_reply("mane ki",context=_ctx).startswith("মানে"),"")
check("variant ekhon ki hobe",
      "এখন" in bot.build_reply("accha bujhsi ekhon ki hobe",context=_ctx),"")
check("no deterministic conversational templates in bot",
      not any(hasattr(bot,n) for n in ("_short_followup_reply",
        "_frustration_reply","_scolding_reply","_office_reply",
        "_outside_reply","_correction_reply","_category_price_reply",
        "_unidentified_product_ask","_normalize_messy")),"")

# --- human handoff wording 30 min, auto-resume 10 min ---
bot.get_ai_reply=_mock_ai_understand
_handoff_variants=[
 "bot er sathe kotha bolte chai na, human er sathe kotha bolbo",
 "automation er sathe kotha chai na, admin er sathe kotha bolbo",
 "আমি বটের সাথে কথা বলতে চাই না, মানুষের সাথে কথা বলবো",
 "admin chai, manush er sathe kotha bolbo",
 "human lagbe, agent er sathe na manush chai",
]
for _i,_txt in enumerate(_handoff_variants):
    _wa=f"88017000106{_i:02d}"
    _t0=time.time(); r=send(payload(_txt,wa=_wa,name="Rahim"))
    check(f"handoff variant {_i} wording 30min resume 10min",r and len(r)==1
          and "আপনি অপেক্ষা করুন" in r[0][1]
          and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
          and "automatic reply বন্ধ" not in r[0][1]
          and "অ্যাডমিন সরাসরি" not in r[0][1]
          and "01337176925" not in r[0][1]
          and "টিমের মানুষ" not in r[0][1]
          and 590 < bot.HUMAN_HANDOFF_PAUSED.get(_wa,0)-_t0 <= 605,r)
    check(f"handoff variant {_i} next silent",
          send(payload("hello",wa=_wa,name="Rahim"))==[])
# pause blocks text/voice/picture; other sender unaffected; expiry resumes
_wa="8801700010600"
bot.transcribe_audio=lambda b,m:"hello, product ta ache?"
check("handoff pause blocks voice",
      send(payload(mtype="audio",extra={"audio":{"id":"hp1"}},wa=_wa,name="Rahim"))==[])
check("handoff pause blocks picture",
      send(payload(mtype="image",extra={"image":{"id":"hp2","caption":"ata ase"}},wa=_wa,name="Rahim"))==[]
      and (bot.RECENT_IMAGES.get(_wa) or {}).get("media_id")!="hp2")
check("handoff other sender unaffected",
      len(send(payload("hello",wa="8801700010699",name="Rahim")))==1)
bot.HUMAN_HANDOFF_PAUSED[_wa]=time.time()-1  # fake time: 10 min over
check("handoff expiry resumes",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1
      and _wa not in bot.HUMAN_HANDOFF_PAUSED)
check("handoff paused helper fake time",
      bot._human_handoff_paused("x1",now=1000)==0
      and (bot.HUMAN_HANDOFF_PAUSED.__setitem__("x1",2800) or
           bot._human_handoff_paused("x1",now=1000)==2800)
      and bot._human_handoff_paused("x1",now=2800)==0)
# voice transcript explicit handoff triggers same pause
bot.transcribe_audio=lambda b,m:"bot er sathe kotha bolte chai na, admin er sathe kotha bolbo"
_wa="8801700010610"; _t0=time.time()
r=send(payload(mtype="audio",extra={"audio":{"id":"hp3"}},wa=_wa,name="Rahim"))
check("voice handoff wording 30min resume 10min",r and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and 590 < bot.HUMAN_HANDOFF_PAUSED.get(_wa,0)-_t0 <= 605,r)
# single faltu / single faltu service: NO handoff pause
for _i,_txt in enumerate(("faltu","faltu service")):
    _wa=f"880170001062{_i}"
    r=send(payload(_txt,wa=_wa,name="Rahim"))
    check(f"single {_txt} no handoff pause",r
          and _wa not in bot.HUMAN_HANDOFF_PAUSED
          and len(send(payload("hello",wa=_wa,name="Rahim")))==1,r)
# repeated strong annoyance -> handoff; strong+stop -> handoff
_wa="8801700010630"
r1=send(payload("khub birokto lagtese",wa=_wa,name="Rahim"))
r2=send(payload("ekdom faltu service",wa=_wa,name="Rahim"))
check("repeated strong annoyed handoff",r1 and r2
      and "দুঃখিত" in r2[0][1] and "৩০ মিনিটের মধ্যে কেউ এসে" in r2[0][1]
      and _wa in bot.HUMAN_HANDOFF_PAUSED
      and send(payload("hello",wa=_wa,name="Rahim"))==[],(r1,r2))
_wa="8801700010631"
r=send(payload("khub birokto, ar reply dio na",wa=_wa,name="Rahim"))
check("strong annoyed + stop handoff",r
      and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and _wa in bot.HUMAN_HANDOFF_PAUSED,r)
# team manual 10-min pause separate: echo does not shorten handoff
_wa="8801700010631"; _exp=bot.HUMAN_HANDOFF_PAUSED[_wa]
_echo={"object":"whatsapp_business_account","entry":[{"changes":[{
    "field":"smb_message_echoes","value":{"message_echoes":[
        {"from":"8801337176925","to":_wa,"id":"wamid.echo-hp",
         "type":"text","text":{"body":"ami admin, bolun"}}]}}]}]}
client.post("/webhook",json=_echo)
check("owner echo separate from handoff",
      bot.HUMAN_HANDOFF_PAUSED.get(_wa)==_exp
      and 590 < bot.HUMAN_PAUSED.get(_wa,0)-time.time() <= 605
      and send(payload("hello",wa=_wa,name="Rahim"))==[])
# identity validation: agent only, never human/team person
check("ai identity human claim rejected",
      not ai.validate_reply("আমি TawZoon টিমের মানুষ, বলুন।","ke apni","")
      and not ai.validate_reply("আমি TawZoon টিম থেকে বলছি।","k apny","")
      and ai.validate_reply("আমি TawZoon-এর এজেন্ট, বলুন।","ke apni","")
      and not ai.validate_reply("আমি সাহায্য করছি, বলুন।","tumi ki ai",""),"")
# hi/hello alone: first (no context, post-restart) + mid, short varied
for _i,_txt in enumerate(("hi","hello","হ্যালো")):
    r=send(payload(_txt,wa=f"880170001064{_i}",name="Rahim"))
    check(f"hi first {_txt} short no pitch",r and len(r[0][1])<60
          and "স্বাগতম" not in r[0][1] and "রিসেলিং" not in r[0][1]
          and "হ্যালো স্যার" not in r[0][1]
          and "download" not in r[0][1],r)
_wa="8801700010650"
send(payload("hoodie kinte chai dam koto",wa=_wa,name="Rahim"))
r=send(payload("hi",wa=_wa,name="Rahim"))
check("hi mid short no pitch",r and len(r[0][1])<60
      and "স্বাগতম" not in r[0][1] and "রিসেলিং" not in r[0][1]
      and "হ্যালো স্যার" not in r[0][1],r)
check("hi build_reply AI wording first context empty",
      bot.build_reply("hi",context="")=="বলুন, শুনছি।","")
# false triggers: bhai/chai/office must not hand off
check("no false handoff bhai office",
      not bot._explicit_human_handoff("bhai, office ta kothay, product chai na ekhon")
      and not bot._explicit_human_handoff("admin panel ta kothay pabo"),"")

# --- AI-first: mocked AI varied wording reaches customer ---
_calls=[]
def _varied_ai(text,context="",**k):
    _calls.append(text)
    return ("আপনার কথাটা বুঝে নিজের ভাষায় ছোট করে বলছি।","mock-varied")
bot.get_ai_reply=_varied_ai
for _q in ("hi","k apny","bujlam na","many ki.","assa bujsi akhone ki hoy",
           "office kothay ki kaj koren","tumi vul reply diso faltu service",
           "ajke weather kemon","hoodie kinte chai dam koto",
           "na bhai kaj na product dam"):
    _r=bot.build_reply(_q,context="customer: hoodie dam\nbusiness: কোন হুডিটা?")
    # Office+work: a reply omitting Mohammadpur/work is
    # completed by the guard (live A-Z defect), not sent as-is.
    _ok=("মোহাম্মদপুর" in _r and "রিসেলিং" in _r) \
        if _q.startswith("office") else "নিজের ভাষায়" in _r
    check(f"AI-first varied {_q}", _ok
          and "download" not in _r and "register" not in _r,_r)
check("AI called for every conversational topic",len(_calls)==10,_calls)
# validation: short 1-2 sentences, no AI links/pitch/fixed hello
check("validation natural 2-3 sentences ok, dump rejected",
      ai.validate_reply("একটা কথা। আরেকটা কথা।","hi","")
      and ai.validate_reply("একটা কথা। আরেকটা কথা। তৃতীয় কথা।","hi","")
      and ai.validate_reply("একটা কথা। আরেকটা কথা। তৃতীয় কথা।",
          "ami kaj korte chai","")
      and not ai.validate_reply("এক। দুই। তিন। চার। পাঁচ।","hi","")
      and not ai.validate_reply("বলুন। https://tawzoon.ai.studio/","hi","")
      and not ai.validate_reply("হ্যালো স্যার, বলুন।","hi","")
      and ai.validate_reply("বলুন, শুনছি।","hi",""),"")
# AI down: known topic answered directly, unknown stalls short
bot.get_ai_reply=lambda *a,**k:(None,None)
_r1=bot.build_reply("office kothay ki kaj koren",context="")
_r2=bot.build_reply("ekta ojana bishoy bolen to",context="")
check("AI down office answered, unknown short stall no pitch",
      "মোহাম্মদপুর" in _r1 and "রিসেলিং" in _r1
      and len(_r2)<60 and "download" not in _r2
      and "রিসেলিং" not in _r2 and "পরিষ্কার করে" not in _r2,(_r1,_r2))
bot.get_ai_reply=_mock_ai_understand

# --- AI reply repair/retry (live 18:35 all fallback) ---
check("repair strips fixed hello keeps answer",
      ai.repair_reply("হ্যালো স্যার, অফিস মোহাম্মদপুর, ঢাকায়। এখানে রিসেলিংয়ের কাজ হয়।",
          "office kothay ki kaj koren","").startswith("অফিস মোহাম্মদপুর")
      and ai.validate_reply(ai.repair_reply(
          "হ্যালো স্যার, অফিস মোহাম্মদপুর, ঢাকায়। এখানে রিসেলিংয়ের কাজ হয়।",
          "office kothay ki kaj koren",""),
          "office kothay ki kaj koren",""),"")
check("no mutilate english/pitch rejected for rewrite",
      ai._validate_reason(ai.repair_reply(
          "বলুন, dashboard link টা দেখুন https://tawzoon.ai.studio/ । রিসেলিং করে আয় করতে পারবেন।",
          "dashboard kothay",""),"dashboard kothay","") in
          ("english-words","unasked-pitch"),"")
check("repair identity human to agent",
      "TawZoon-এর এজেন্ট" in ai.repair_reply(
          "আমি TawZoon টিমের মানুষ, বলুন।","k apny","")
      and ai.validate_reply(ai.repair_reply(
          "আমি TawZoon টিমের মানুষ, বলুন।","k apny",""),"k apny",""),"")
check("no mutilate missing sorry/office rejected",
      ai._validate_reason(ai.repair_reply("অফিসটা ঢাকায়।",
          "tumi vul reply diso, office kothay ki kaj koren",""),
          "tumi vul reply diso, office kothay ki kaj koren","")
          in ("correction-no-sorry","office-work-incomplete"),"")
check("validate reason exact",
      ai._validate_reason("হ্যালো স্যার, বলুন।","hi","")=="fixed-hello"
      and ai._validate_reason("এক। দুই। তিন।","hi","")==""
      and ai._validate_reason("বলুন।","hi","")=="","")
check("600 char beautiful allowed",
      ai.validate_reply("গুছিয়ে বলছি, " + "কথাটা সহজ করে বুঝিয়ে দিচ্ছি, " * 12 + "শেষে ঠিকটা জানাচ্ছি।","hi",""),"")
# diverse slots: Groq not crowded out by Gemini keys
_div=ai._diverse_slots([(f"Gemini#{i}","gemini",f"k{i}","","m") for i in range(1,8)]
    +[("Groq#1","openai","g","u","m"),("OpenRouter","openai","o","u","m")],limit=6)
check("diverse slots include groq+openrouter",
      any(x[0]=="Groq#1" for x in _div)
      and any(x[0]=="OpenRouter" for x in _div),_div)
# correction retry: first reply generic-only, retry fixes it
_orig_slots2,_orig_gem=ai.provider_slots,ai._ask_gemini
ai.provider_slots=lambda:[("Gemini#1","gemini","k1","","m")]
_retry_calls=[]
def _retry_gem(key,model,msg,*a,**k):
    _retry_calls.append(msg)
    if "rejected" not in msg:
        return "কথাটা আরেকটু পরিষ্কার করে বলবেন?"
    return "জি, অফিস মোহাম্মদপুর, ঢাকায়। এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।"
ai._ask_gemini=_retry_gem
_r,_prov=ai.get_ai_reply("office kothay ki kaj koren")
check("correction retry once fixes rejected reply",
      _r and "মোহাম্মদপুর" in _r
      and sum("rejected" in c for c in _retry_calls)==1,(_r,_retry_calls))
# remaining-slot retry: wave1 empty, untried slot answers
ai.provider_slots=lambda:[(f"Gemini#{i}","gemini",f"k{i}","","m") for i in range(1,9)]
ai._ask_gemini=lambda key,*a,**k: ("জি, বলুন, শুনছি।" if key=="k7" else None)
_r,_prov=ai.get_ai_reply("hi")
check("retry untried slots before fallback",_r=="জি, বলুন, শুনছি।",_r)
# all providers truly down -> None (fallback only then)
ai._ask_gemini=lambda *a,**k: None
check("all providers down returns none",ai.get_ai_reply("hi")==(None,None),"")
ai.provider_slots,ai._ask_gemini=_orig_slots2,_orig_gem
# handoff exact wording, no automatic/admin-sorasori anywhere
check("handoff wording exact substance",
      bot._start_human_handoff("8801700010999","explicit")
      =="ঠিক আছে, আপনি অপেক্ষা করুন। ৩০ মিনিটের মধ্যে কেউ এসে আপনার সাথে কথা বলবে।"
      and "automatic" not in __import__("faq").HANDOFF_REPLY
      and "অ্যাডমিন সরাসরি" not in __import__("faq").HANDOFF_REPLY,"")


# --- 429 quota failover (Railway logs 18:35) + communication ---
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear()
_orig_slots3,_orig_gem3,_orig_oai=ai.provider_slots,ai._ask_gemini,ai._ask_openai_compatible
ai.provider_slots=lambda:[("Gemini#1","gemini","k1","","gemini-3.8-flash"),
    ("Gemini#2","gemini","k2","","gemini-3.8-flash"),
    ("Groq#1","openai","g1","https://groq.example/v1","llama-test")]
_tried=[]
def _quota_gem(key,model,msg,*a,**k):
    _tried.append((key,model))
    if model=="gemini-3.8-flash":
        ai._record_status("gemini",key,model,429); return None
    return "জি, অফিস মোহাম্মদপুর, ঢাকায়। এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।"
ai._ask_gemini=_quota_gem
ai._ask_openai_compatible=lambda *a,**k: "জি, বলুন, শুনছি।"
_r,_prov=ai.get_ai_reply("office kothay ki kaj koren")
check("429 fails over to other model, reply not fallback",
      _r and "মোহাম্মদপুর" in _r
      and any(m!="gemini-3.8-flash" for _k,m in _tried),(_r,_tried))
check("429 slot in cooldown, not retried same model/key",
      ai._in_cooldown(("Gemini#1","gemini","k1","","gemini-3.8-flash"))
      and _tried.count(("k1","gemini-3.8-flash"))==1,_tried)
_tried.clear()
_r,_prov=ai.get_ai_reply("office kothay ki kaj koren")
check("cooled 429 slot skipped next message",
      _r and ("k1","gemini-3.8-flash") not in _tried
      and ("k2","gemini-3.8-flash") not in _tried,(_r,_tried))
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear()
ai.provider_slots,ai._ask_gemini,ai._ask_openai_compatible=_orig_slots3,_orig_gem3,_orig_oai
# communication only: work/join beautiful + exactly 3 links;
# section = own link only; outside topic stays in topic
bot.get_ai_reply=lambda text,context="",**k:(
    "কাজটা ঘরে বসেই শুরু করতে পারবেন। প্রোডাক্ট শেয়ার করে অর্ডার এলেই আপনার আয় হবে, রেফারেন্স থেকেও আয় আছে। নিচের ধাপগুলো একে একে করুন।","mock")
_r=bot.build_reply("ami kaj korte chai, kivabe shuru korbo",context="")
check("work join beautiful + 3 links once",
      _r.count("tawzoon.ai.studio/download")==1
      and _r.count("tawzoon.ai.studio/register")==1
      and _r.count("youtube.com/shorts")==1
      and "ঘরে বসেই" in _r,_r)
bot.get_ai_reply=lambda text,context="",**k:(
    "ড্যাশবোর্ডে ঢুকলেই ব্যালেন্স আর আয়ের হিসাব দেখতে পারবেন।","mock")
_r=bot.build_reply("dashboard link den",context="")
check("section dashboard own link only",
      "tawzoon.ai.studio/dashboard" in _r
      and "download" not in _r and "register" not in _r,_r)
bot.get_ai_reply=lambda text,context="",**k:(
    "আজকের আবহাওয়ার ঠিক খবরটা আমার কাছে নাই। বাইরে বের হলে ছাতা সাথে রাখলে ভালো হবে।","mock")
_r=bot.build_reply("ajke weather kemon hobe",context="")
check("outside topic in-topic no pitch/links",
      "আবহাওয়া" in _r and "রিসেলিং" not in _r
      and "tawzoon.ai.studio" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand


# --- communication polish (live: team identity, formal long,
# double comma/title, assa push, unneeded sorry) ---
for _bad in ("আমি TawZoon টিম থেকে বলছি, সাহায্য করছি।",
             "আমি TawZoon টিমের একজন, বলুন।",
             "টিমের পক্ষ থেকে বলছি, বলুন।",
             "আমাদের টিম থেকে বলছি।",
             "আমি একজন মানুষ, বলুন।",
             "আমি টিমের সদস্য, বলুন।"):
    _r=ai.repair_reply(_bad,"k apny","")
    check(f"polish identity variant {_bad[:18]}",
          "এজেন্ট" in _r and "টিম" not in _r and "মানুষ" not in _r
          and ai.validate_reply(_r,"k apny",""),_r)
_r=ai.repair_reply("অফিস মোহাম্মদপুরে, এখানে টিমের কাজ আর রিসেলিং হয়।",
    "office kothay ki kaj koren","")
check("polish legit team-work fact kept",
      "টিমের কাজ" in _r and ai.validate_reply(
          _r,"office kothay ki kaj koren",""),_r)
_r=ai.repair_reply("আন্তরিকভাবে ক্ষমাপ্রার্থী স্যার, ভুল রিপ্লাই দিয়েছি। "
    "ঠিকটা হলো অফিস মোহাম্মদপুরে। আরেকটা লম্বা লাইন এখানে আছে।",
    "tumi vul reply diso","")
check("strong formal-ish clear 3 sentences allowed",
      ai.validate_reply(_r,"tumi vul reply diso","")
      and "আরেকটা লম্বা লাইন" in _r,_r)
_r=ai.repair_reply("দুঃখিত স্যার, অফিস মোহাম্মদপুরে। এখানে রিসেলিং হয়।",
    "office kothay ki kaj koren","")
check("polish no sorry for voice office question",
      "দুঃখিত" not in _r and "স্যার" not in _r
      and "মোহাম্মদপুর" in _r
      and ai.validate_reply(_r,"office kothay ki kaj koren",""),_r)
check("stray sorry not a stall reason",
      ai.validate_reply("দুঃখিত, অফিস মোহাম্মদপুরে।",
          "office kothay",""),"")
_r=ai.repair_reply("জি স্যার,, ড্যাশবোর্ডে ব্যালেন্স দেখতে পারবেন, স্যার।",
    "dashboard link den","")
check("double comma/title repaired clean, answer kept",
      ",," not in _r and _r.count("স্যার")<=1
      and ai.validate_reply(_r,"dashboard link den",""),_r)
for _i in range(5):
    _r=bot.add_respect("ড্যাশবোর্ডে,, ব্যালেন্স দেখতে পারবেন, স্যার।\n"
        "https://tawzoon.ai.studio/dashboard","Rahim",sender="polish1")
    check(f"polish add_respect no double comma/title {_i}",
          ",," not in _r and _r.count("স্যার")==1,_r)
_r=ai.repair_reply("এখন রিসেলিং শুরু করুন, আয় হবে। "
    "নাকি প্রোডাক্টের দাম জানতে চান?","assa bujsi akhone ki hoy","")
check("polish assa reselling push rejected",
      ai._validate_reason(_r,"assa bujsi akhone ki hoy","")
          in ("assa-reselling-push","unasked-pitch"),_r)
_r=ai.repair_reply("আজকের আবহাওয়ার ঠিক খবরটা আমার কাছে নাই। "
    "বাইরে গেলে ছাতা রাখলে ভালো হবে। আরেকটা বাড়তি লাইন।",
    "ajke weather kemon hobe","")
check("weather 3 natural sentences allowed not cut",
      ai.validate_reply(_r,"ajke weather kemon hobe","")
      and "আরেকটা বাড়তি লাইন" in _r,_r)
check("strong prompt 2-3 sentences delivery fact assa",
      "2-3 natural sentences" in ai.SYSTEM_PROMPT
      and "inside Dhaka 70" in ai.SYSTEM_PROMPT
      and "outside Dhaka 120" in ai.SYSTEM_PROMPT
      and "next-step CHOICE" in ai.SYSTEM_PROMPT
      and "at most ONCE" in ai.SYSTEM_PROMPT,"")


# --- remaining defects (mixed 15 pass / 3 partial): identity
# variants, broken fragment sentences, assa choice, unneeded
# sorry prefix, blaming bujlam tone ---
for _bad in ("আমি TawZoon-এর টিম থেকে বলছি।",
             "আমি TawZoon টিম হয়ে বলছি।",
             "TawZoon টিম থেকে আপনার সাথে কথা বলছি।",
             "আমাদের টিমের পক্ষ থেকে বলছি, বলুন।",
             "টিম থেকে বলছি।"):
    _r=ai.repair_reply(_bad,"k apny","")
    check(f"defect identity always agent {_bad[:18]}",
          "TawZoon-এর এজেন্ট" in _r and "টিম" not in _r
          and ai.validate_reply(_r,"k apny",""),_r)
check("defect identity claim rejected raw",
      ai._validate_reason("TawZoon টিম থেকে আপনার সাথে কথা বলছি।",
          "k apny","")=="forbidden-identity-or-form","")
_r=ai.repair_reply("টিম হিসেবে কাজ করতে পারবেন, রিসেলিংও আছে।",
    "team hisabe kaj","")
check("defect legit team-hisabe work kept",
      "টিম হিসেবে কাজ" in _r and ai.validate_reply(_r,"team hisabe kaj",""),_r)
_r=ai.repair_reply("আজকের আবহাওয়ার লাইভ তথ্য আমার। "
    "কাছে নেই, তাই ঠিক বলতে পারছি না।","ajke weather kemon","")
check("defect weather fragment rejected not merged",
      "আমার।" in _r and ai._validate_reason(
          _r,"ajke weather kemon","")=="incomplete-sentence",_r)
_r=ai.repair_reply("ড্যাশবোর্ডের লিংকটা নিচে।","dashboard link dao","")
check("defect dashboard niche rejected not completed",
      _r=="ড্যাশবোর্ডের লিংকটা নিচে।" and ai._validate_reason(
          _r,"dashboard link dao","")=="incomplete-sentence",_r)
_r=ai.repair_reply("ড্যাশবোর্ডের লিংকটা নিচে । দেওয়া হলো।",
    "dashboard link dao","")
check("defect dashboard fragment rejected not merged",
      ai._validate_reason(_r,"dashboard link dao","")
          =="incomplete-sentence",_r)
check("defect incomplete sentence rejected raw",
      ai._validate_reason("আজকের তথ্য আমার।","weather","")
      =="incomplete-sentence","")
_r=ai.repair_reply("এখন প্রোডাক্টটার ছবি পাঠালেই দামটা জানিয়ে দিচ্ছি।",
    "assa bujsi akhone ki hoy","")
check("assa complete next-step allowed not appended",
      "নাকি" not in _r and ai.validate_reply(
          _r,"assa bujsi akhone ki hoy",""),_r)
check("assa short complete allowed",
      ai.validate_reply("এখন ছবিটা পাঠাবেন।",
          "assa bujsi akhone ki hoy",""),"")
_r=ai.repair_reply("দুঃখিত, ভুল বুঝেছিলাম। অফিস মোহাম্মদপুর, "
    "ঢাকা, বাংলাদেশে। এখানে রিসেলিং হয়।","office kothay ki kaj koren","")
check("defect office unneeded sorry prefix stripped",
      "দুঃখিত" not in _r and "ভুল বুঝেছিলাম" not in _r
      and "মোহাম্মদপুর" in _r
      and ai.validate_reply(_r,"office kothay ki kaj koren",""),_r)
check("vul bujhchilam clear answer allowed",
      ai.validate_reply("ভুল বুঝেছিলাম, অফিস মোহাম্মদপুরে।",
          "office kothay",""),"")
_r=ai.repair_reply("সহজ করে বলি, আগের কথাটাই বলছি। "
    "কোন অংশটা বুঝেন নাই?","bujlam na","")
check("bujlam blaming repaired warm, answer kept",
      "বুঝেন নাই" not in _r and ai.validate_reply(_r,"bujlam na",""),_r)
check("blaming raw repaired warm",
      "বুঝেন নাই" not in ai.repair_reply(
          "কোন অংশটা বুঝেন নাই?","bujlam na",""),"")


# --- broken sentences/address (live 23 steps, 3 partials+) ---
check("live weather amar fragment rejected",
      ai._validate_reason("আজকের আবহাওয়ার খবর আমার।",
          "ajke weather kemon hobe","")=="incomplete-sentence","")
check("live assa choice beautiful, short complete allowed",
      ai.validate_reply("হ্যাঁ, আচ্ছা বুঝেছি।",
          "assa bujsi akhone ki hoy","")
      and ai.validate_reply(
          "এখন প্রোডাক্টের দাম জানতে চান, নাকি অন্য কিছু?",
          "assa bujsi akhone ki hoy",""),"")
check("office clear order allowed, beautiful order ok",
      ai.validate_reply("আমাদের অফিস ঢাকার মোহাম্মদপুরে, বাংলাদেশে। "
          "এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।",
          "office kothay ki kaj koren","")
      and ai.validate_reply("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে। "
          "এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।",
          "office kothay ki kaj koren",""),"")
_r=ai.repair_reply("এবং আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে। "
    "এখানে রিসেলিং হয়।","office kothay ki kaj koren","")
check("live voice ebong prefix safe-stripped complete",
      not _r.startswith("এবং")
      and ai.validate_reply(_r,"office kothay ki kaj koren","")
      and ai._validate_reason("এবং অফিস মোহাম্মদপুরে।",
          "office kothay","")=="incomplete-sentence",_r)
check("live bujlam misattribute rejected, explain ok",
      ai._validate_reason("আমি বুঝলাম না, আবার বলবেন?",
          "bujlam na","")=="bujlam-misattribute"
      and ai.validate_reply("কোন অংশটা আবার বলব?",
          "bujlam na","")
      and ai.validate_reply("সহজ করে বলছি, আগের কথাটাই আবার বলছি। "
          "কোন অংশটা আবার বলব?","bujlam na",""),"")
check("live delivery both titles rejected",
      ai._validate_reason("ডেলিভারি চার্জ অর্ডারের সময় দেখতে পারবেন, স্যার। "
          "আর কিছু জানতে চান, ম্যাম?","delivery charge koto","")
          =="both-titles","")
_r=bot.add_respect("ডেলিভারি চার্জ অর্ডারের সময় দেখতে পারবেন, স্যার। "
    "আর কিছু জানতে চান, ম্যাম?","Rahim",sender="lock-sir")
check("address locked sir never maam",
      "ম্যাম" not in _r and _r.count("স্যার")==1,_r)
_r=bot.add_respect("টাকা ড্যাশবোর্ড থেকে তুলতে পারবেন, স্যার। "
    "আর কিছু জানতে চান, ম্যাম?","Sadia",sender="lock-maam")
check("address locked maam never sir",
      "স্যার" not in _r and _r.count("ম্যাম")==1,_r)
bot.add_respect("বলুন, শুনছি।","Rahim",sender="lock-fix")
_r=bot.add_respect("বলুন, স্যার।","Rahim",sender="lock-fix",
    customer_text="ami meye, ma'am bolen")
check("address correction relocks maam",
      "স্যার" not in _r and "ম্যাম" in _r,_r)
_r=bot.add_respect("বলুন, ম্যাম।","Rahim",sender="lock-fix",
    customer_text="ekhon ki hobe")
check("address lock persists after correction",
      "স্যার" not in _r and "ম্যাম" in _r,_r)
check("live app check-kore fragment rejected",
      ai._validate_reason("অ্যাপটা চেক করে।",
          "app download hocche na","")=="incomplete-sentence"
      and ai._validate_reason("ডাউনলোড লিংকটা নিচে দিলাম। "
          "অ্যাকাউন্ট খুলে রেজিস্ট্রেশন করুন, গাইড ভিডিও দেখুন।",
          "app download hocche na","")=="download-pitch","")
bot.get_ai_reply=lambda text,context="",**k:(
    "সমস্যা নাই, এই লিংক থেকে আবার ডাউনলোড করে দেখুন।","mock")
_r=bot.build_reply("app download hocche na",context="")
check("app download problem download link only",
      _r.count("tawzoon.ai.studio/download")==1
      and "register" not in _r and "youtube" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand
_long6=" ".join(f"কথা {i} ঠিক আছে।" for i in range(1,7))
_r=bot.add_respect(_long6,"Rahim",sender="no-truncate")
check("add_respect never truncates sentences",
      all(f"কথা {i}" in _r for i in range(1,7)),_r)
# correction retry rewrites broken sentence whole
_orig_slots4,_orig_gem4=ai.provider_slots,ai._ask_gemini
ai.provider_slots=lambda:[("Gemini#1","gemini","k1","","m")]
_retry2=[]
def _retry_broken(key,model,msg,*a,**k):
    _retry2.append(msg)
    if "rejected" not in msg:
        return "আজকের আবহাওয়ার খবর আমার।"
    return "আজকের আবহাওয়ার ঠিক খবরটা আমার কাছে নাই।"
ai._ask_gemini=_retry_broken
_r,_prov=ai.get_ai_reply("ajke weather kemon hobe")
check("correction retry rewrites broken sentence",
      _r=="আজকের আবহাওয়ার ঠিক খবরটা আমার কাছে নাই।"
      and any("incomplete-sentence" in c for c in _retry2),(_r,_retry2))
ai.provider_slots,ai._ask_gemini=_orig_slots4,_orig_gem4



# --- strong beautiful restore (15 Dec evening: weak stall) ---
check("delivery fact correct amounts validate, wrong rejected",
      ai.validate_reply("ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে ১২০ টাকা।",
          "delivery charge koto","")
      and ai.validate_reply("ঢাকার ভিতরে ডেলিভারি চার্জ 70 টাকা, বাইরে 120 টাকা।",
          "delivery charge koto","")
      and not ai.validate_reply("ঢাকার ভিতরে ডেলিভারি চার্জ ১৭০ টাকা।",
          "delivery charge koto","")
      and not ai.validate_reply("ঢাকার বাইরে ডেলিভারি চার্জ ৭০ টাকা, ভিতরে ১২০ টাকা।",
          "delivery charge koto",""),"")
_r=ai.repair_reply("ঢাকার ভিতরে delivery charge ৭০ টাকা, স্যার। বাইরে ১২০ টাকা, ম্যাম।",
    "delivery charge koto","")
check("delivery both titles repaired one title, fact kept",
      not ("স্যার" in _r and "ম্যাম" in _r) and "৭০" in _r
      and ai.validate_reply(_r,"delivery charge koto",""),_r)
bot.get_ai_reply=lambda *a,**k:(None,None)
_r=bot.build_reply("delivery charge koto",context="")
check("AI down delivery 70/120 direct no stall no link",
      "৭০ টাকা" in _r and "১২০ টাকা" in _r
      and "চেক করে" not in _r and "http" not in _r,_r)
_r=bot.build_reply("app download hocche na",context="")
check("AI down app troubleshooting download link only",
      "ইন্টারনেট" in _r and "স্টোরেজ" in _r and "স্ক্রিনশট" in _r
      and _r.count("tawzoon.ai.studio/download")==1
      and "register" not in _r and "youtube" not in _r,_r)
_r=bot.build_reply("na amake madam bolen",context="")
_r2=bot.add_respect(_r,"Rahim",sender="strong-madam",
                    customer_text="na amake madam bolen")
check("AI down madam clean ack only madam",
      "ম্যাম বলেই ডাকব" in _r and "স্যার" not in _r2
      and _r2.count("ম্যাম")==1,(_r,_r2))
_r=bot.build_reply("hoodie kinte chai dam koto",context="")
check("AI down hoodie complete sentence + home link",
      "কোন হুডিটা" in _r and "ছবি, নাম বা কোড" in _r
      and "জানিয়ে দিচ্ছি।" in _r
      and "https://tawzoon.ai.studio/" in _r
      and "চেক করে" not in _r,_r)
_r=bot.build_reply("assa bujsi akhone ki hoy",
    context="customer: hoodie dam koto\nbusiness: কোন হুডিটা?")
check("AI down assa next-step choice no stall",
      "নাকি" in _r and "চেক করে" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand
# salvage: provider answers but correction still hard-invalid
_orig_slots5,_orig_gem5=ai.provider_slots,ai._ask_gemini
ai.provider_slots=lambda:[("Gemini#1","gemini","k1","","m")]
ai._ask_gemini=lambda *a,**k: "অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে।"
_r,_prov=ai.get_ai_reply("office kothay ki kaj koren")
check("salvage office partial true answer, never stall",
      _r and "মোহাম্মদপুর" in _r and "চেক করে" not in _r,_r)
ai._ask_gemini=lambda *a,**k: ("ইন্টারনেটটা চেক করে নিচের লিংক থেকে আবার ডাউনলোড করে দেখুন। "
    "অ্যাকাউন্ট খুলে রেজিস্ট্রেশন করুন, গাইড ভিডিও দেখুন।")
_r,_prov=ai.get_ai_reply("app download hocche na")
check("salvage app help sentence, pitch sentence dropped",
      _r and "ইন্টারনেট" in _r and "রেজিস্ট্রেশন" not in _r,_r)
ai._ask_gemini=lambda *a,**k: ("হুডির দাম ডিজাইন অনুযায়ী আলাদা হয়। "
    "কোন হুডিটা নিতে চান, ছবিটা পাঠালে")
_r,_prov=ai.get_ai_reply("hoodie kinte chai dam koto")
check("salvage hoodie complete sentence, fragment dropped",
      _r=="হুডির দাম ডিজাইন অনুযায়ী আলাদা হয়।",_r)
ai.provider_slots,ai._ask_gemini=_orig_slots5,_orig_gem5


# --- remaining A-Z defects: truncated endings / office /
# title lock / blame / repetition / assumed picture ---
for _frag,_ask in (
    ("আজকের আবহাওয়া অ্যাপ থেকে জেনে।","ajke weather kemon hobe"),
    ("আপনার মোবাইল নম্বরটি।","address change korbo"),
    ("ফেরতের বিষয়টা এখানে।","customer product ferot dise"),
    ("ড্যাশবোর্ড ভিজিট।","dashboard link dao"),
    ("ব্যালেন্স চেক।সেখান","balance koto ache")):
    check(f"A-Z truncated ending rejected {_frag[-12:]}",
          ai._validate_reason(_frag,_ask,"")=="incomplete-sentence"
          and ai._salvage_reply(_frag,_ask,"")=="",_frag)
_r=ai._salvage_reply("ব্যালেন্স ড্যাশবোর্ডে দেখতে পারবেন। চেক।সেখান",
    "balance koto ache","")
check("A-Z salvage keeps complete, drops glued fragments",
      _r=="ব্যালেন্স ড্যাশবোর্ডে দেখতে পারবেন।",_r)
_r=ai._salvage_reply("আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে।",
    "office kothay ar ekhane ki kaj koren","")
check("A-Z office salvage completes work part",
      "মোহাম্মদপুর" in _r and "রিসেলিং" in _r
      and "রেফারেন্স" in _r,_r)
_r=ai._salvage_reply("দুঃখিত, ভুল বুঝেছিলাম।",
    "apnader office kothay ekhane ki kaj koren","")
check("A-Z office voice generic sorry -> office+work",
      "মোহাম্মদপুর" in _r and "রিসেলিং" in _r
      and "রেফারেন্স" in _r,_r)
bot.get_ai_reply=lambda *a,**k:(
    "আমাদের অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে, স্যার।","mock")
_r=bot.build_reply("office kothay ar ekhane ki kaj koren",context="")
check("A-Z office text guard adds work, never omits",
      "মোহাম্মদপুর" in _r and "রিসেলিং" in _r
      and "রেফারেন্স" in _r,_r)
bot.get_ai_reply=lambda *a,**k:("দুঃখিত, ভুল বুঝেছিলাম।","mock")
_r=bot.build_reply("apnader office kothay, ekhane ki kaj koren",
    context="")
check("A-Z office voice guard answers office+work",
      "মোহাম্মদপুর" in _r and "রিসেলিং" in _r
      and "রেফারেন্স" in _r,_r)
bot.add_respect("ঠিক আছে, এখন থেকে ম্যাম বলেই ডাকব।","Rahim",
    sender="az-lock",customer_text="na amake madam bolen")
_r=bot.add_respect("অফিস মোহাম্মদপুর, ঢাকা, বাংলাদেশে, স্যার। "
    "এখানে রিসেলিং আর রেফারেন্সের কাজ হয়।","Rahim",
    sender="az-lock",
    context="customer: sir bolen\ncustomer: office kothay",
    customer_text="office kothay ar ekhane ki kaj koren")
check("A-Z title lock persists, no sir flip after madam",
      "স্যার" not in _r and _r.count("ম্যাম")==1
      and "মোহাম্মদপুর" in _r,_r)
_r=bot._apply_locked_title(
    "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ। বলুন স্যার, কী জানতে চান?",
    "Rahim",sender="az-lock",customer_text="assalamu alaikum")
check("A-Z salam path keeps locked madam",
      "স্যার" not in _r and "ম্যাম" in _r,_r)
check("A-Z madam blame rejected",
      ai._validate_reason("আপনি আগে বলেননি কেন, ম্যাম? ঠিক আছে।",
          "na amake madam bolen","")=="title-correction-blame","")
_r=ai._salvage_reply("আপনি আগে বলেননি কেন, ম্যাম?",
    "na amake madam bolen","")
check("A-Z madam blame salvage clean ack only madam",
      "ম্যাম বলেই ডাকব" in _r and "বলেননি" not in _r
      and "স্যার" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:(
    "আপনার আগে বলা উচিত ছিল, ম্যাম।","mock")
_r=bot.build_reply("na amake madam bole dakben",context="")
check("A-Z madam blame guard clean ack",
      "ম্যাম বলেই ডাকব" in _r and "উচিত ছিল" not in _r,_r)
check("A-Z reference repetition rejected",
      ai._validate_reason("রেফারেন্সে কেউ যোগ দিলে রেফারেন্স "
          "ইনকাম হয়। রেফারেন্স ইনকাম থেকে আয় বাড়ে।",
          "reference income ache naki","")=="repetition","")
_r=ai.repair_reply("রেফারেন্স ইনকাম আছে। রেফারেন্স ইনকাম আছে।",
    "ami kaj korte chai, reference income ache naki","")
check("A-Z reference duplicate sentence deduped",
      _r.count("রেফারেন্স ইনকাম আছে")==1
      and ai.validate_reply(
          _r,"ami kaj korte chai, reference income ache naki",""),_r)
check("A-Z correction assumes picture rejected",
      ai._validate_reason("দুঃখিত, ভুল বুঝেছিলাম। ছবিটা পাঠান।",
          "tumi vul reply diso","")=="correction-assumes-picture"
      and ai.validate_reply("দুঃখিত, ভুল বুঝেছিলাম। ছবিটা পাঠান।",
          "tumi vul reply diso",
          "customer: hoodie dam koto"),"")
_r=ai._salvage_reply("দুঃখিত, ভুল বুঝেছিলাম। ছবিটা পাঠান।",
    "tumi vul reply diso","")
check("A-Z correction salvage sorry kept, picture dropped",
      "দুঃখিত" in _r and "ছবি" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand

# --- last defects: madam semantics / balance লিংকে। /
# reference-income stall ---
check("last madam wrong semantics rejected",
      ai._validate_reason("ঠিক আছে ম্যাম, আপনাকে আর কখনো বলা হবে না।",
          "na amake madam bolen","")=="title-correction-semantics","")
_r=ai._salvage_reply("ঠিক আছে ম্যাম, আপনাকে আর কখনো বলা হবে না।",
    "na amake madam bolen","")
check("last madam semantics salvage clean ack only",
      _r.startswith("ঠিক আছে, এখন থেকে ম্যাম বলেই ডাকব।")
      and "কখনো" not in _r and "স্যার" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:(
    "ঠিক আছে ম্যাম, আপনাকে আর কখনো বলা হবে না।","mock")
_r=bot.build_reply("na amake madam bolen",context="")
check("last madam semantics guard clean ack only",
      "ম্যাম বলেই ডাকব" in _r and "কখনো" not in _r,_r)
check("last balance লিংকে। truncated rejected",
      ai._validate_reason("ব্যালেন্স দেখতে এই লিংকে ।",
          "amar balance koto ache","")=="incomplete-sentence"
      and ai._salvage_reply("ব্যালেন্স দেখতে এই লিংকে ।",
          "amar balance koto ache","")=="","")
_r=ai._salvage_reply("ব্যালেন্স ড্যাশবোর্ডে দেখতে পারবেন। এই লিংকে ।",
    "amar balance koto ache","")
check("last balance salvage complete kept, fragment dropped",
      _r=="ব্যালেন্স ড্যাশবোর্ডে দেখতে পারবেন।",_r)
bot.get_ai_reply=lambda *a,**k:("ব্যালেন্স দেখতে এই লিংকে ।","mock")
_r=bot.build_reply("amar balance koto ache",context="")
check("last balance guard direct answer + dashboard link",
      "ব্যালেন্স দেখতে পারবেন" in _r and "লিংকে ।" not in _r
      and "tawzoon.ai.studio/dashboard" in _r,_r)
bot.get_ai_reply=lambda *a,**k:(None,None)
_r=bot.build_reply("amar balance koto ache",context="")
check("last AI down balance direct no stall + dashboard",
      "ব্যালেন্স দেখতে পারবেন" in _r and "চেক করে" not in _r
      and "tawzoon.ai.studio/dashboard" in _r,_r)
_r=bot.build_reply("reference income kivabe pabo",context="")
check("last AI down reference income direct, never stall",
      "রেফারেল লিংক" in _r and "টিমে" in _r and "কমিশন" in _r
      and "ড্যাশবোর্ডের রেফারেল" in _r
      and "tawzoon.ai.studio/dashboard" in _r
      and "চেক করে" not in _r and "জানাচ্ছি" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:("একটু চেক করে জানাচ্ছি।","mock")
_r=bot.build_reply("reference income kivabe pabo",context="")
check("last reference stall guard direct answer",
      "রেফারেল লিংক" in _r and "কমিশন" in _r
      and "tawzoon.ai.studio/dashboard" in _r
      and "জানাচ্ছি" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:(None,None)
_r=bot.build_reply("referral income kivabe pabo",context="")
check("last AI down referral income direct + dashboard",
      "রেফারেল লিংক" in _r and "কমিশন" in _r
      and "tawzoon.ai.studio/dashboard" in _r
      and "জানাচ্ছি" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand

# --- delivery charge truncation: both amounts always ---
_live_trunc=("ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর "
             "ঢাকার বাইরে, ম্যাম।")
check("delivery live truncation missing 120 rejected",
      ai._validate_reason(_live_trunc,"delivery charge koto","")
          =="delivery-charge-incomplete"
      and ai._validate_reason("ঢাকার বাইরে, ম্যাম।",
          "delivery charge koto","")
          =="delivery-charge-incomplete","")
check("delivery missing either amount rejected, both ok",
      ai._validate_reason("ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা।",
          "delivery charge koto","")
          =="delivery-charge-incomplete"
      and ai._validate_reason("ঢাকার বাইরে ডেলিভারি চার্জ ১২০ টাকা।",
          "delivery charge koto","")
          =="delivery-charge-incomplete"
      and ai._validate_reason("ডেলিভারি চার্জ অর্ডারের সময় দেখতে পারবেন।",
          "delivery charge koto","")
          =="delivery-charge-incomplete"
      and ai.validate_reply(
          "ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে ১২০ টাকা।",
          "delivery charge koto",""),"")
_r=ai._salvage_reply(_live_trunc,"delivery charge koto","")
check("delivery salvage incomplete -> direct 70/120 fact",
      "৭০ টাকা" in _r and "১২০ টাকা" in _r
      and "বাইরে, ম্যাম" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:(_live_trunc,"mock")
_r=bot.build_reply("delivery charge koto",context="")
check("delivery guard incomplete -> direct 70/120 fact",
      "৭০ টাকা" in _r and "১২০ টাকা" in _r
      and "বাইরে, ম্যাম" not in _r,_r)
_r=bot.add_respect(_live_trunc,"Sadia",sender="delivery-trunc",
    customer_text="delivery charge koto")
check("delivery add_respect incomplete -> direct 70/120",
      "৭০ টাকা" in _r and "১২০ টাকা" in _r
      and "বাইরে, ম্যাম" not in _r,_r)
bot.get_ai_reply=lambda *a,**k:(
    "ঢাকার ভিতরে ডেলিভারি চার্জ ৭০ টাকা, আর ঢাকার বাইরে "
    "১২০ টাকা, ম্যাম।","mock")
_r=bot.add_respect(bot.build_reply("delivery charge koto",context=""),
    "Sadia",sender="delivery-complete",
    customer_text="delivery charge koto")
check("delivery complete 120 taka before madam never eaten",
      "৭০ টাকা" in _r and "১২০ টাকা" in _r
      and "বাইরে, ম্যাম" not in _r,_r)
bot.get_ai_reply=_mock_ai_understand

# --- pause rule: wording 30 min, AI auto-resumes 10 min ---
check("pause constants 10 min auto-resume",
      bot.HANDOFF_PAUSE_SECONDS==600
      and bot.MANUAL_PAUSE_SECONDS==600,"")
_wa="8801700010700"; _t0=time.time()
r=send(payload("admin chai, manush er sathe kotha bolbo",
    wa=_wa,name="Rahim"))
check("pause handoff wording 30, timer 10",
      r and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and 590 < bot.HUMAN_HANDOFF_PAUSED.get(_wa,0)-_t0 <= 605,r)
bot.HUMAN_HANDOFF_PAUSED[_wa]=time.time()+1  # just before 10 min
check("pause handoff silent before 10 min",
      send(payload("hello",wa=_wa,name="Rahim"))==[])
bot.HUMAN_HANDOFF_PAUSED[_wa]=time.time()-1  # after 10 min
check("pause handoff customer after 10 min gets reply",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1
      and _wa not in bot.HUMAN_HANDOFF_PAUSED)
def _echo(_wa,_id,_body="ami team theke bolchi"):
    return {"object":"whatsapp_business_account","entry":[{"changes":[{
        "field":"smb_message_echoes","value":{"message_echoes":[
            {"from":"8801337176925","to":_wa,"id":_id,
             "type":"text","text":{"body":_body}}]}}]}]}
_wa="8801700010701"; _t0=time.time()
client.post("/webhook",json=_echo(_wa,"wamid.echo-10a"))
_exp=bot.HUMAN_PAUSED.get(_wa,0)
check("pause manual timer 10 min from manual reply",
      590 < _exp-_t0 <= 605,_exp-_t0)
check("pause manual silent, customer msg does not extend",
      send(payload("hello",wa=_wa,name="Rahim"))==[]
      and bot.HUMAN_PAUSED.get(_wa)==_exp)
bot.transcribe_audio=lambda b,m:"hello"
check("pause manual blocks voice and picture, per chat",
      send(payload(mtype="audio",extra={"audio":{"id":"mp1"}},
          wa=_wa,name="Rahim"))==[]
      and send(payload(mtype="image",
          extra={"image":{"id":"mp2","caption":"ata ase"}},
          wa=_wa,name="Rahim"))==[]
      and (bot.RECENT_IMAGES.get(_wa) or {}).get("media_id")!="mp2"
      and len(send(payload("hello",wa="8801700010702",
          name="Rahim")))==1)
bot.HUMAN_PAUSED[_wa]=time.time()+60  # team still talking
_t0=time.time()
client.post("/webhook",json=_echo(_wa,"wamid.echo-10b",
    "team ekhono kotha bolche"))
check("pause manual last reply resets 10 min timer",
      590 < bot.HUMAN_PAUSED.get(_wa,0)-_t0 <= 605
      and send(payload("hello",wa=_wa,name="Rahim"))==[])
bot.HUMAN_PAUSED[_wa]=time.time()-1  # 10 min after last manual
check("pause manual AI reconnects after 10 min",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1
      and _wa not in bot.HUMAN_PAUSED)

# --- pause seconds env override (short live test) ---
check("pause env unset defaults 600 each",
      bot.handoff_pause_seconds()==600
      and bot.manual_pause_seconds()==600,"")
os.environ["HANDOFF_PAUSE_SECONDS"]="30"
os.environ["MANUAL_PAUSE_SECONDS"]="60"
check("pause env override 30/60 read live",
      bot.handoff_pause_seconds()==30
      and bot.manual_pause_seconds()==60,"")
_wa="8801700010703"; _t0=time.time()
r=send(payload("admin chai, manush er sathe kotha bolbo",
    wa=_wa,name="Rahim"))
check("pause env handoff timer 30s, wording still 30 min",
      r and "৩০ মিনিটের মধ্যে কেউ এসে" in r[0][1]
      and 25 < bot.HUMAN_HANDOFF_PAUSED.get(_wa,0)-_t0 <= 35,r)
check("pause env handoff silent inside 30s",
      send(payload("hello",wa=_wa,name="Rahim"))==[])
bot.HUMAN_HANDOFF_PAUSED[_wa]=time.time()-1  # 30s over
check("pause env handoff resumes after 30s",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1
      and _wa not in bot.HUMAN_HANDOFF_PAUSED)
_wa="8801700010704"; _t0=time.time()
client.post("/webhook",json=_echo(_wa,"wamid.echo-env60"))
check("pause env manual timer 60s from manual reply",
      55 < bot.HUMAN_PAUSED.get(_wa,0)-_t0 <= 65,
      bot.HUMAN_PAUSED.get(_wa,0)-_t0)
check("pause env manual silent inside 60s",
      send(payload("hello",wa=_wa,name="Rahim"))==[])
bot.HUMAN_PAUSED[_wa]=time.time()-1  # 60s over
check("pause env manual AI reconnects after 60s",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1
      and _wa not in bot.HUMAN_PAUSED)
for _bad in ("", "abc", "0", "-30"):
    os.environ["HANDOFF_PAUSE_SECONDS"]=_bad
    os.environ["MANUAL_PAUSE_SECONDS"]=_bad
    check(f"pause env invalid {_bad!r} falls back 600",
          bot.handoff_pause_seconds()==600
          and bot.manual_pause_seconds()==600,"")
os.environ["HANDOFF_PAUSE_SECONDS"]="99999999"
check("pause env huge value capped at 1 day",
      bot.handoff_pause_seconds()==86400,"")
os.environ.pop("HANDOFF_PAUSE_SECONDS",None)
os.environ.pop("MANUAL_PAUSE_SECONDS",None)
check("pause env removed restores 600 each",
      bot.handoff_pause_seconds()==600
      and bot.manual_pause_seconds()==600,"")


# --- stale webhook replay / persistent dedupe ---
_wa="8801700010801"
_p=payload("আচ্ছা",wa=_wa,name="Rahim")
_p["entry"][0]["changes"][0]["value"]["messages"][0]["timestamp"]=str(int(time.time())-4*3600)
check("stale customer message no out-of-sequence reply",
      send(_p)==[] and _wa not in bot.RECENT_CONTEXT)
check("stale guard 10 min default", bot.stale_message_seconds()==600,"")
check("stale missing timestamp allowed",
      not bot._is_stale_message({"id":"x"}) and not bot._is_stale_message({"timestamp":"bad"}),"")
check("stale future timestamp allowed",
      not bot._is_stale_message({"timestamp":str(int(time.time())+3600)}),"")
_wa="8801700010802"
_e=_echo(_wa,"wamid.echo-stale")
_e["entry"][0]["changes"][0]["value"]["message_echoes"][0]["timestamp"]=str(int(time.time())-4*3600)
client.post("/webhook",json=_e)
check("stale manual echo does not pause now", _wa not in bot.HUMAN_PAUSED,"")
check("fresh message after stale still replies",
      len(send(payload("hello",wa=_wa,name="Rahim")))==1)
# persistent dedupe survives in-memory clear (restart, same fs)
check("dedupe first time new", bot.already_seen("wamid.persist-1")==False)
bot.SEEN_MESSAGE_IDS.clear(); bot._SEEN_SET.clear()
bot._load_seen_ids()
check("dedupe survives restart via file", bot.already_seen("wamid.persist-1")==True)

# --- username / BSUID sender (no phone number) ---
def _username_payload(text, bsuid, username, name, phone=None):
    n[0]+=1
    msg={"id":f"wamid.{n[0]}","timestamp":str(int(time.time())),
         "type":"text","text":{"body":text},
         "from_user_id":bsuid,"username":username}
    contact={"profile":{"name":name,"username":username},
             "user_id":bsuid}
    if phone:
        msg["from"]=phone; contact["wa_id"]=phone
    return {"object":"whatsapp_business_account","entry":[{
        "changes":[{"field":"messages","value":{
            "messaging_product":"whatsapp",
            "contacts":[contact],"messages":[msg]}}]}]}
_bs="BD.13491208655302741918"
r=send(_username_payload("hello",_bs,"alisa.rahman","Alisa Rahman"))
check("username BSUID sender gets AI reply to BSUID",
      r and r[0][0]==_bs and "শুনছি" in r[0][1], r)
r=send(_username_payload("na amake madam bolen",_bs,"alisa.rahman","Alisa Rahman"))
check("username sender title lock madam",
      r and "স্যার" not in r[0][1]
      and bot._TITLE_LOCK.get(_bs)=="ম্যাম", r)
check("username context keyed by BSUID",
      _bs in bot.RECENT_CONTEXT and bot._TITLE_LOCK.get(_bs)=="ম্যাম","")
# same person later with number shared: same chat/title/context
r=send(_username_payload("k apny",_bs,"alisa.rahman","Alisa Rahman",
                         phone="8801700010901"))
check("BSUID+phone alias replies to phone, title kept",
      r and r[0][0]=="8801700010901" and "স্যার" not in r[0][1], r)
check("alias migrated context/title to phone key",
      "8801700010901" in bot.RECENT_CONTEXT
      and bot._TITLE_LOCK.get("8801700010901")=="ম্যাম","")
# manual echo to BSUID pauses that chat
_bs2="BD.99887766554433221100"
r=send(_username_payload("hello",_bs2,"rahim.k","Rahim"))
_e={"object":"whatsapp_business_account","entry":[{"changes":[{
    "field":"smb_message_echoes","value":{"message_echoes":[
        {"to_user_id":_bs2,"recipient_user_id":_bs2,
         "id":"wamid.echo-bsuid","type":"text",
         "text":{"body":"ami team theke bolchi"}}]}}]}]}
client.post("/webhook",json=_e)
check("manual echo BSUID pauses chat",
      _bs2 in bot.HUMAN_PAUSED
      and send(_username_payload("hello",_bs2,"rahim.k","Rahim"))==[])
bot.HUMAN_PAUSED.pop(_bs2,None)
# send_message payload fields
_posts=[]
_orig_post=bot._post
bot._post=lambda payload: _posts.append(payload) or True
_real_send_message(_bs2,"hi"); _real_send_message("8801700010902","hi")
_real_send_message("@some.username","hi")
bot._post=_orig_post
check("send BSUID uses recipient field, phone uses to, username refused",
      _posts[0].get("recipient")==_bs2 and "to" not in _posts[0]
      and _posts[1].get("to")=="8801700010902"
      and len(_posts)==2, _posts)


# --- Skyline: Facebook comment screenshot is NOT a product ---
_info=ai.parse_screenshot_extraction(
    '{"kind":"text","sku":"","name":"Tamanna Moni","ambiguous":true,'
    '"candidates":[{"sku":"","name":"Tamanna Moni"}],'
    '"visible_text":"অভিজ্ঞতা আছে। আমি কাজ করতে আগ্রহী।"}')
check("parser text screenshot clears product name/candidates",
      _info.get("kind")=="text" and _info.get("name")==""
      and _info.get("candidates")==[] and not _info.get("ambiguous")
      and "কাজ করতে আগ্রহী" in _info.get("visible_text",""), _info)
_info=ai.parse_screenshot_extraction(
    '{"kind":"text","sku":"SKU-32633","name":"Rahim",'
    '"visible_text":"ei code ta SKU-32633 ache?"}')
check("parser text screenshot keeps visible SKU only",
      _info.get("sku")=="32633" and _info.get("name")=="", _info)
check("ocr merge non-product longest visible text",
      ai._merge_ocr([{"kind":"text","visible_text":"short"},
                     {"kind":"other","visible_text":"longer text here"}]
                    ).get("visible_text")=="longer text here","")

bot.search_live_product_result=fake_result
bot.fetch_catalog=lambda name:[product_search.normalise_product(c) for c in CATALOG]
_sky_visible=("Tamanna Moni: অভিজ্ঞতা আছে। আমি কাজ করতে আগ্রহী। "
              "TawZoon: পাইকারি রেটে প্রোডাক্ট নিয়ে কাজ করতে পারবেন। "
              "ইনবক্স করুন, বিস্তারিত বলতেছি।")
_visual_calls=[]
bot.visual_search_live=lambda b,m=None: (_visual_calls.append(1),
                                        ("not_found",None,[]))[1]
bot.fetch_image_bytes=lambda mid:(b"sky-"+str(mid).encode(),"image/jpeg")
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"text","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":_sky_visible}
_ai_seen=[]
def _sky_ai(text,context="",**k):
    _ai_seen.append(text)
    return ("TawZoon-এ অনেক ধরনের প্রোডাক্ট আর ক্যাটাগরি আছে, "
            "সবগুলো নিচের লিংকে দেখতে পারবেন। স্ক্রিনশটের মতো "
            "পাইকারি রেটে নিয়ে রিসেলিংও করতে পারবেন।","mock")
bot.get_ai_reply=_sky_ai
r=shot("sky1","8801700011001","কি প্রোডাক্ট আছে আপনাদের?")
check("Skyline visual first, then AI context, no exact-not-found",
      r and "পাই নাই" not in r[0][1] and "ক্যাটাগরি" in r[0][1]
      and "রিসেলিং" in r[0][1] and _visual_calls, r)
check("Skyline AI got screenshot text + caption",
      _ai_seen and "কাজ করতে আগ্রহী" in _ai_seen[-1]
      and "কি প্রোডাক্ট আছে আপনাদের?" in _ai_seen[-1]
      and "NOT a product" in _ai_seen[-1], _ai_seen)
check("Skyline home + work links appended",
      r and "https://tawzoon.ai.studio/\n" in r[0][1]+"\n"
      and "tawzoon.ai.studio/download" in r[0][1]
      and "tawzoon.ai.studio/register" in r[0][1]
      and "youtube.com/shorts" in r[0][1], r)
# generic chat screenshot, no reselling: AI only, no work pitch links
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"text","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":"Rahim: kalke dekha hobe. Karim: thik ache."}
bot.get_ai_reply=lambda text,context="",**k:(
    "স্ক্রিনশটে কালকে দেখা হওয়ার কথা বলা আছে।","mock")
_visual_calls.clear()
r=shot("sky2","8801700011002","eta ki?")
check("chat screenshot visual first, AI, no exact-not-found/work links",
      r and "দেখা হওয়ার" in r[0][1] and "পাই নাই" not in r[0][1]
      and "download" not in r[0][1] and _visual_calls, r)
# visible SKU inside a text screenshot still exact product
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"text","sku":"32633","name":"","ambiguous":False,
    "candidates":[],"visible_text":"ei code ta SKU-32633 ache?"}
_visual_calls.clear()
r=shot("sky3","8801700011003","eta ache?")
check("text screenshot visible SKU exact price/link",
      r and "SKU-32633" in r[0][1] and "800" in r[0][1]
      and "?product=SKU-32633" in r[0][1] and not _visual_calls, r)

# --- product recognition regression: brown/grid/absent/SKU/price ---
bot.get_ai_reply=_mock_ai_understand
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"product","sku":"","name":"Premium Stylish North Face Hoodie",
    "ambiguous":False,"candidates":[]}
r=shot("reg-brown","8801700011004","eta ache?")
check("regression product screenshot exact name/price",
      r and "SKU-32633" in r[0][1] and "800" in r[0][1]
      and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1], r)
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"product","sku":"","name":"","ambiguous":True,
    "candidates":[{"sku":"32633","name":"A"},{"sku":"32633","name":"B"}]}
r=shot("reg-grid","8801700011005","ata ase")
check("regression grid unique SKU claimed",
      r and "SKU-32633" in r[0][1] and "800" in r[0][1]
      and "কোন প্রোডাক্টটা" not in r[0][1], r)
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"product","sku":"","name":"","ambiguous":False,"candidates":[]}
r=shot("reg-absent","8801700011006","eta ache?")
check("regression absent product exact-not-found + home",
      r and "পাই নাই" in r[0][1] and "?product=" not in r[0][1]
      and "tawzoon.ai.studio/" in r[0][1] and _visual_calls, r)
r=send(payload("SKU-32633",wa="8801700011007",name="Rahim"))
check("regression caption SKU exact selling price only",
      r and "SKU-32633" in r[0][1] and "800" in r[0][1]
      and "941" not in r[0][1] and "?product=SKU-32633" in r[0][1], r)

# --- OCR eyes: same quota failover as conversation (15 Dec logs:
# OCR only tried gemini-3.8-flash/flash-latest 429, never lite) ---
_orig_slots4,_orig_gem4=ai.provider_slots,ai._ask_gemini
ai.provider_slots=lambda:[("Gemini#1","gemini","k1","","gemini-3.8-flash"),
    ("Gemini#2","gemini","k2","","gemini-3.8-flash")]
_text_json=('{"kind":"text","sku":"","name":"","ambiguous":false,'
    '"candidates":[],"visible_text":"Tamanna: kaj korte agrohi"}')
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear()
_tried=[]
def _ocr_quota(key,model,msg,*a,**k):
    _tried.append((key,model))
    if model in ("gemini-3.8-flash","gemini-flash-latest"):
        ai._record_status("gemini",key,model,429); return None
    return _text_json
ai._ask_gemini=_ocr_quota
_info=ai.extract_screenshot_product_info(
    image_bytes=_buf.getvalue(),image_mime="image/jpeg",
    caption="ki product ache?")
check("ocr 429 dead models fail over to lite, reads text screenshot",
      _info.get("kind")=="text" and "agrohi" in _info.get("visible_text","")
      and any("lite" in m for _k,m in _tried)
      and _tried.count(("k1","gemini-3.8-flash"))==1
      and _tried.count(("k2","gemini-flash-latest"))==1,(_info,_tried))
check("ocr 429 slots enter cooldown",
      ai._in_cooldown(("Gemini#1","gemini","k1","","gemini-3.8-flash"))
      and ai._in_cooldown(("Gemini#2","gemini","k2","","gemini-flash-latest")),
      _tried)
_tried.clear()
_info=ai.extract_screenshot_product_info(
    image_bytes=_buf.getvalue(),image_mime="image/jpeg",
    caption="ki product ache?")
check("ocr cooled dead slots never retried next screenshot",
      _info.get("kind")=="text"
      and ("k1","gemini-3.8-flash") not in _tried
      and ("k2","gemini-flash-latest") not in _tried,(_info,_tried))
# whole first diagonal wave dead -> untried rest wave reads it
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear(); _tried.clear()
_diag={("k1","gemini-3.8-flash"),("k2","gemini-3.5-flash-lite"),
       ("k1","gemini-flash-lite-latest"),("k2","gemini-flash-latest")}
def _ocr_rest(key,model,msg,*a,**k):
    _tried.append((key,model))
    if (key,model) in _diag or "lite" not in model:
        ai._record_status("gemini",key,model,429); return None
    return _text_json
ai._ask_gemini=_ocr_rest
_info=ai.extract_screenshot_product_info(
    image_bytes=_buf.getvalue(),image_mime="image/jpeg",caption="eta ki?")
check("ocr first wave all 429, rest lite wave reads screenshot",
      _info.get("kind")=="text" and ("k1","gemini-3.5-flash-lite") in _tried
      and all(_tried.count(c)==1 for c in _diag),(_info,_tried))
# crop retry: untried fresh slots, dead combos not retried
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear(); _tried.clear()
_full=_buf.getvalue()
def _ocr_crop(key,model,msg,*a,**k):
    _tried.append((key,model))
    if model in ("gemini-3.8-flash","gemini-flash-latest"):
        ai._record_status("gemini",key,model,429); return None
    if k.get("image_bytes")==_full:
        return ('{"kind":"product","sku":"","name":"",'
                '"ambiguous":false,"candidates":[]}')
    return ('{"kind":"product","sku":"34375","name":"",'
            '"ambiguous":false,"candidates":[]}')
ai._ask_gemini=_ocr_crop
_info=ai.extract_screenshot_product_info(
    image_bytes=_full,image_mime="image/jpeg",caption="ata ase")
check("ocr crop retry fresh lite finds SKU, dead not retried",
      _info.get("sku")=="34375"
      and _tried.count(("k1","gemini-3.8-flash"))==1
      and _tried.count(("k2","gemini-flash-latest"))==1,(_info,_tried))
# every Gemini slot cooled down -> OCR tries none of them
time.sleep(1)  # let abandoned early-exit OCR threads settle
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear(); _tried.clear()
for _s in ai._expanded_slots(ai.provider_slots()):
    ai._SLOT_COOLDOWN[(_s[0],_s[1],ai._key_fp(_s[2]),_s[4])]=time.time()+1800
ai._ask_gemini=lambda key,model,msg,*a,**k:(_tried.append((key,model)),_text_json)[1]
_info=ai.extract_screenshot_product_info(
    image_bytes=_full,image_mime="image/jpeg",caption="eta ki?")
check("ocr all slots in cooldown tries none, returns empty",
      _info=={} and not _tried,(_info,_tried))
ai._SLOT_COOLDOWN.clear(); ai._PROVIDER_STATUS.clear()
ai.provider_slots,ai._ask_gemini=_orig_slots4,_orig_gem4

# --- general eyes: any picture read text/logo/context; logo != product ---
_info=ai.parse_screenshot_extraction(
    '{"kind":"logo","sku":"","name":"TawZoon","candidates":[],'
    '"visible_text":"TawZoon logo"}')
check("parser logo kind clears brand name",
      _info.get("kind")=="logo" and _info.get("name")==""
      and "TawZoon" in _info.get("visible_text",""), _info)
_info=ai.parse_screenshot_extraction(
    '{"kind":"product","sku":"","name":"TawZoon","candidates":[],'
    '"visible_text":"TawZoon"}')
check("parser brand-only name downgraded product->logo",
      _info.get("kind")=="logo" and _info.get("name")=="", _info)
_info=ai.parse_screenshot_extraction(
    '{"kind":"product","sku":"","name":"","candidates":[],'
    '"visible_text":"Tamanna Moni comment: kaj korte agrohi. Reply inbox"}')
check("parser comment markers downgrade empty product->text",
      _info.get("kind")=="text", _info)
_info=ai.parse_screenshot_extraction(
    '{"kind":"product","sku":"","name":"","candidates":[],'
    '"visible_text":""}')
check("parser plain product photo stays product (absent path)",
      _info.get("kind")=="product", _info)
_long="line "*300
_info=ai.parse_screenshot_extraction(
    '{"kind":"text","visible_text":"call 01337176925 '+_long+'"}')
check("parser visible_text all-text 1200, phone redacted",
      len(_info.get("visible_text",""))>500
      and len(_info.get("visible_text",""))<=1200
      and "01337176925" not in _info.get("visible_text",""), _info)
check("ocr merge logo beats empty product slot",
      ai._merge_ocr([{"kind":"product","name":"","visible_text":""},
                     {"kind":"logo","visible_text":"TawZoon"}]
                    ).get("kind")=="logo","")
check("ocr merge real product name still beats app_ui slot",
      ai._merge_ocr([{"kind":"app_ui","visible_text":"TawZoon header"},
                     {"kind":"product","name":"Premium Hoodie",
                      "visible_text":""}]).get("name")=="Premium Hoodie","")
# bot: logo picture -> visual first, then AI, no exact-not-found
_visual_calls.clear()
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"logo","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":"TawZoon"}
bot.get_ai_reply=lambda text,context="",**k:(
    "এটা TawZoon-এর লোগো। কিভাবে সাহায্য করতে পারি, বলুন।","mock")
r=shot("logo1","8801700011011","eta ki?")
check("logo picture visual first, AI reply, no exact-not-found",
      r and "লোগো" in r[0][1] and "পাই নাই" not in r[0][1]
      and _visual_calls, r)
# bot: OCR empty + logo -> structured second eye clear -> AI
bot.extract_screenshot_product_info=lambda **k:{}
bot.visual_search_live=lambda b,m=None: (_visual_calls.append(1),
                                        ("not_found",None,[]))[1]
bot.classify_clear_nonproduct_picture=lambda **k:{
    "kind":"logo","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":"TawZoon"}
bot.get_ai_reply=lambda text,context="",**k:(
    "এটা TawZoon-এর লোগো, প্রোডাক্ট না।","mock")
_visual_calls.clear()
r=shot("logo2","8801700011012","eta ki?")
check("ocr-empty clear logo second-eye, visual first, no not-found",
      r and "লোগো" in r[0][1] and "পাই নাই" not in r[0][1]
      and _visual_calls, r)
# bot: OCR empty + absent product -> classifier not clear,
# generic AI must never override exact-not-found
bot.classify_clear_nonproduct_picture=lambda **k:None
_ai_calls=[]
bot.get_ai_reply=lambda text,context="",**k:(
    _ai_calls.append(1),
    ("হুডির কালেকশন আছে, সবগুলো দেখতে পারবেন।","mock"))[1]
r=shot("absent2","8801700011013","eta ache?")
check("ocr-empty absent exact-not-found, generic AI never called",
      r and "পাই নাই" in r[0][1] and "?product=" not in r[0][1]
      and "কালেকশন" not in r[0][1] and not _ai_calls, r)

# --- eyes priority regression (live): exact visual wins ---
_prod34696=product_search.normalise_product({
    "nameEn":"Stylish Hoodie for Men","productCode":"SKU-34696",
    "sellingPrice":755,"regularPrice":900,"stockStatus":"in_stock",
    "sizes":["M","L","XL"],"isActive":True})
_order=[]
bot.visual_search_live=lambda b,m=None: (
    _order.append("visual"),("found",_prod34696,["hoodie"]))[1]
bot.get_ai_reply=lambda text,context="",**k:(
    _order.append("ai"),
    ("হুডির অনেক কালেকশন আছে, পছন্দ করে নিন।","mock"))[1]
for _kind,_vis in (("other","hoodie collection"),
                   ("text","comment reply inbox hoodie"),
                   ("logo","TawZoon hoodie")):
    bot.extract_screenshot_product_info=lambda _k=_kind,_v=_vis,**k:{
        "kind":_k,"sku":"","name":"","ambiguous":False,
        "candidates":[],"visible_text":_v}
    _order.clear()
    r=shot("prio-"+_kind,"880170001102"+str(len(_kind)),"eta ache?")
    check(f"visual exact SKU-34696/755 wins over OCR {_kind}",
          r and "SKU-34696" in r[0][1] and "755" in r[0][1]
          and "900" not in r[0][1]
          and "?product=SKU-34696" in r[0][1]
          and "কালেকশন" not in r[0][1]
          and _order==["visual"], (r,_order))
# absent drone: sellable other, visual not-found -> exact only
bot.visual_search_live=lambda b,m=None: (
    _order.append("visual"),("not_found",None,["drone"]))[1]
bot.extract_screenshot_product_info=lambda **k:{
    "kind":"other","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":"drone camera"}
_order.clear()
r=shot("prio-drone","8801700011030","eta ache?")
check("absent drone exact-not-found, no generic available AI",
      r and "পাই নাই" in r[0][1] and "?product=" not in r[0][1]
      and "কালেকশন" not in r[0][1] and _order==["visual"],
      (r,_order))
# ai classifier gate: only clear text/logo/app survives
_orig_extract=ai.extract_screenshot_product_info
for _kind,_want in (("product",False),("other",False),
                    ("text",True),("logo",True),("app_ui",True)):
    ai.extract_screenshot_product_info=lambda _k=_kind,**k:{
        "kind":_k,"sku":"","name":"","ambiguous":False,
        "candidates":[],"visible_text":"visible words"}
    check(f"second-eye classifier kind={_kind} clear={_want}",
          bool(ai.classify_clear_nonproduct_picture(
              image_bytes=b"x"))==_want, _kind)
ai.extract_screenshot_product_info=lambda **k:{
    "kind":"text","sku":"","name":"","ambiguous":False,
    "candidates":[],"visible_text":""}
check("second-eye classifier text without visible text not clear",
      ai.classify_clear_nonproduct_picture(image_bytes=b"x") is None,"")
ai.extract_screenshot_product_info=_orig_extract
bot.classify_clear_nonproduct_picture=lambda **k:None
bot.get_ai_reply=_mock_ai_understand


# --- lite OCR payload: minimal inline image+text, no config ---
class _Resp:
    status_code=200; text=""
    def json(self):
        return {"candidates":[{"content":{"parts":[
            {"text":'{"kind":"text","visible_text":"hi"}'}]}}]}
_posts=[]
_orig_post=ai.requests.post
ai.requests.post=lambda url,**k:(_posts.append((url,k.get("json"))),_Resp())[1]
_out=ai._ask_gemini("k","gemini-3.5-flash-lite","Read it",
    image_bytes=b"img",image_mime="image/jpeg",
    system_prompt=ai.EXTRACT_PROMPT,temperature=0,
    max_tokens=1600,json_mode=True)
_pl=_posts[-1][1]
check("lite OCR minimal payload no generationConfig/system",
      _out and "generationConfig" not in _pl
      and "system_instruction" not in _pl
      and "safetySettings" not in _pl
      and list(_pl)==["contents"]
      and "inline_data" in str(_pl)
      and "kind" in _pl["contents"][0]["parts"][0]["text"], _pl)
_out=ai._ask_gemini("k","gemini-flash-lite-latest","Read it",
    image_bytes=b"img",image_mime="image/jpeg",
    system_prompt=ai.EXTRACT_PROMPT,json_mode=True)
_pl=_posts[-1][1]
check("flash-lite-latest OCR minimal payload too",
      "generationConfig" not in _pl and "inline_data" in str(_pl), _pl)
_out=ai._ask_gemini("k","gemini-3.8-flash","Read it",
    image_bytes=b"img",image_mime="image/jpeg",
    system_prompt=ai.EXTRACT_PROMPT,json_mode=True)
_pl=_posts[-1][1]
check("big model OCR payload unchanged json+thinking",
      _pl.get("generationConfig",{}).get("responseMimeType")
          =="application/json"
      and "thinkingConfig" in _pl.get("generationConfig",{}), _pl)
# big model 400 on OCR config -> one minimal retry, then reads
class _Resp400(_Resp):
    status_code=400; text="INVALID_ARGUMENT"
_seq=[_Resp400(),_Resp()]
ai.requests.post=lambda url,**k:(_posts.append((url,k.get("json"))),
                                 _seq.pop(0))[1]
_out=ai._ask_gemini("k","gemini-3.8-flash","Read it",
    image_bytes=b"img",image_mime="image/jpeg",
    system_prompt=ai.EXTRACT_PROMPT,json_mode=True)
check("ocr 400 minimal retry reads screenshot",
      _out and "generationConfig" not in _posts[-1][1], _posts[-1])
ai.requests.post=_orig_post


print(f"\n{total[0]} checks, {len(fails)} failures" + ("" if fails else " — ALL PASS"))
sys.exit(1 if fails else 0)
