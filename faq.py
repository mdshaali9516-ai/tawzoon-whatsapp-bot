# ============================================================
#  INTENT + BUILT-IN REPLIES — TawZoon WhatsApp bot
#
#  The bot first UNDERSTANDS what the customer wants
#  (detect_intent), then replies for that intent. Known
#  intents are answered here directly — fast, always in
#  Bangla, links always correct. Unknown/complex messages
#  go to the AI layer (ai.py); if every AI fails, this file
#  still gives a sensible reply, so a reply NEVER fails.
#
#  Sha Ali's rules (14 Dec 2026, NEW_BOT_SPEC.md):
#    - 3 links in serial, NO hashtags:
#        register -> app download -> guide video
#    - WhatsApp channel: NEVER share any contact number here;
#      the customer is already talking on WhatsApp.
#    - Moderator not needed now -> offer reselling/reference.
#    - Team work coming very soon, not now.
#    - Never invent prices, delivery charge/time, or office.
#    - Never say a number of resellers.
#    - Never give a recruitment form link.
#    - Sound human, never mention AI/bot.
# ============================================================

REGISTER_LINK = "https://tawzoon.ai.studio/register"
DOWNLOAD_LINK = "https://tawzoon.ai.studio/download"
GUIDE_LINK = "https://youtube.com/shorts/In_FoAMyM7Q?feature=share"
WHATSAPP = "01337176925"  # legacy constant; never sent on WhatsApp
TAWZOON_SITE = "https://tawzoon.ai.studio/"

# The 3 links, nicely in serial — exactly as Sha Ali gave them,
# minus the hashtags (he said those went by mistake).
LINKS_BLOCK = (
    "প্রথমে অ্যাপটা ডাউনলোড করুন:\n"
    f"{DOWNLOAD_LINK}\n\n"
    "তারপর এখানে অ্যাকাউন্ট তৈরি করুন:\n"
    f"{REGISTER_LINK}\n\n"
    "না বুঝলে এই ছোট ভিডিওটা দেখুন:\n"
    f"{GUIDE_LINK}"
)

# Emergency / human handoff on WhatsApp: no number is ever sent
# back to a customer who is already chatting on WhatsApp.
HANDOFF_REPLY = (
    "ঠিক আছে, একটু অপেক্ষা করুন। আমাদের টিম থেকে একজন সরাসরি "
    "আপনার সাথে এখানেই কথা বলবে।"
)
PRODUCT_FALLBACK_REPLY = (
    "একটু অপেক্ষা করুন। এই ওয়েবসাইটে ঢুকে উপরে সার্চ আইকনে "
    "প্রোডাক্টের ছবি দিয়ে সার্চ করে সব ডিটেইলস দেখতে পারবেন:\n"
    + TAWZOON_SITE
)

# ------------------------------------------------------------
#  INTENT DETECTION
#  Customers write Bangla, Banglish, or English — keywords
#  cover all three. Order matters: specific intents first
#  (moderator/salary/download...) before general ones
#  (kaj/greeting), so "moderator kaj korte chai" is a
#  moderator question, not a general kaj question.
# ------------------------------------------------------------
_INTENT_KEYWORDS = [
    ("human_handoff", [
        "ai এর সাথে", "ai-এর সাথে", "ai er sathe", "ai diye na",
        "মানুষের সাথে কথা", "manusher sathe kotha", "human",
        "মালিকের সাথে", "maliker sathe", "সাপোর্ট টিম", "support team",
        "সরাসরি কথা", "shorasori kotha", "আসল মানুষ", "real person",
    ]),
    ("withdraw", [
        "withdraw", "উইথড্র", "টাকা তুলবো", "taka tulbo", "টাকা উত্তোলন",
        "taka uthano", "বিকাশে টাকা", "bkash e taka", "নগদে টাকা",
        "পেমেন্ট কিভাবে পাবো", "payment kivabe",
    ]),
    ("dashboard_help", ["dashboard e ki", "dashboard ki", "ড্যাশবোর্ডে কি", "ড্যাশবোর্ড কি", "dashboard theke", "ড্যাশবোর্ড থেকে"]),
    ("orders_tracking", ["order status", "order tracking", "tracking", "track order", "অর্ডার স্ট্যাটাস", "অর্ডার ট্র্যাকিং", "ট্র্যাকিং", "order koi", "অর্ডার কোথায়", "orders page", "অর্ডারস পেজ", "pending order", "delivered order", "cancelled order", "returned order"]),
    ("cart_checkout", ["cart", "কার্ট", "checkout", "চেকআউট", "add to cart", "sale price change", "profit hisab", "প্রফিট হিসাব"]),
    ("balance_income", ["balance", "ব্যালেন্স", "income history", "ইনকাম হিস্ট্রি", "commission koto", "কমিশন কত", "add balance", "ব্যালেন্স যোগ", "wallet", "ওয়ালেট"]),
    ("courses_help", ["course", "কোর্স", "training video", "ট্রেনিং ভিডিও", "guideline video panel"]),
    ("campaign_video", ["campaign", "ক্যাম্পেইন", "video generator", "ভিডিও জেনারেটর", "poster", "পোস্টার", "1080p video", "video edit app", "ভিডিও এডিট অ্যাপ"]),
    ("notifications_help", ["notification", "নোটিফিকেশন", "notice", "নোটিশ"]),
    ("profile_account", ["profile edit", "প্রোফাইল এডিট", "change password", "পাসওয়ার্ড পরিবর্তন", "login history", "লগইন হিস্ট্রি", "logout other", "অন্য ডিভাইস লগআউট"]),
    ("create_website", ["create website", "ওয়েবসাইট তৈরি", "nijer shop", "নিজের শপ", "shop link", "শপ লিংক", "website banabo", "ওয়েবসাইট বানাব"]),
    ("home_shop", ["home page", "হোম পেজ", "category", "ক্যাটাগরি", "wishlist", "উইশলিস্ট", "favourite", "favorite", "ফেভারিট", "copy post", "image download product", "sku copy"]),
    ("product_page", ["size select", "সাইজ সিলেক্ট", "product page", "প্রোডাক্ট পেজ", "stock ache", "স্টক আছে", "return policy product", "রিটার্ন পলিসি"]),
    ("support_help", ["help support", "হেল্প সাপোর্ট", "support page", "সাপোর্ট পেজ", "faq", "জিজ্ঞাসা"]),
    ("product_buy", [
        "এটা নিবো", "eta nibo", "এটা নিতে চাই", "eta nite chai",
        "কিনতে চাই", "kinte chai", "অর্ডার করতে চাই", "order korte chai",
        "এই প্রোডাক্টটা চাই", "product ta nibo",
    ]),
    ("marketing", ["marketing kivabe","মার্কেটিং কিভাবে","post korbo kothay","share korbo kivabe","group e post","কোন গ্রুপে","sell kivabe korbo","বিক্রি করবো কিভাবে","customer pabo kivabe","order pabo kivabe"]),
    ("app_help", [
        "অ্যাপে বুঝতেছি না", "app e bujhtesi na", "app e bujhi na", "guide video", "গাইড ভিডিও", "প্রোফাইল আইকন", "profile icon",
        "ভিডিও কোথায়", "video kothay", "অ্যাপের ভিতরে", "app er vitore",
    ]),
    ("emergency", [
        "জরুরি", "urgent", "emergency", "সমস্যা", "problem", "অভিযোগ",
        "complaint", "অ্যাক্টিভ", "active korun", "activate", "activation",
        "অ্যাকাউন্ট খুলেছি", "account khulechi", "login hocche na",
        "লগইন হচ্ছে না", "টাকা পাইনি", "taka paini", "প্রতারণা", "fraud",
        "রাগ", "angry",
    ]),
    ("moderator", [
        "moderator", "modarator", "মডারেটর", "মডারেটার", "mod lagbe",
        "মড লাগবে",
    ]),
    ("salary", [
        "salary", "স্যালারি", "বেতন", "beton", "fixed salary",
        "মাসিক বেতন", "চাকরি", "chakri", "job", "জব",
    ]),
    ("download_help", [
        "download korte parsi na", "download hocche na", "ডাউনলোড হচ্ছে না",
        "ডাউনলোড করতে পারছি না", "app download", "অ্যাপ ডাউনলোড",
        "download link", "ডাউনলোড লিংক", "app pabo", "অ্যাপ পাবো",
        "install", "ইনস্টল",
    ]),
    ("registration_help", [
        "registration", "রেজিস্ট্রেশন", "register", "অ্যাকাউন্ট খুলবো",
        "account khulbo", "account khulte", "অ্যাকাউন্ট খুলতে",
        "sign up", "signup", "কিভাবে খুলবো", "kivabe khulbo",
        "বুঝতেছি না", "bujhtesi na", "bujhina", "বুঝি না", "বুঝতে পারছি না",
    ]),
    ("reference", [
        "reference", "রেফারেন্স", "refer", "রেফার", "রেফারেন্স ইনকাম",
        "রেফারেন্স ইনকাম",
    ]),
    ("team", [
        "team", "টিম", "team hisabe", "টিম হিসেবে",
    ]),
    ("money", [
        "টাকা লাগবে", "taka lagbe", "টাকা দিতে হবে", "taka dite hobe",
        "অগ্রিম", "advance", "ফি", "fee", "খরচ", "khoroch",
        "টাকা লাগে", "কোনো টাকা", "free", "ফ্রি",
    ]),
    ("product_price", [
        "দাম", "price", "প্রাইস", "মূল্য", "কত টাকা", "product", "প্রোডাক্ট",
        "পণ্য", "ponno", "showroom", "শোরুম", "office", "অফিস",
        "delivery charge", "ডেলিভারি চার্জ", "ডেলিভারি", "delivery",
        "কিনতে চাই", "kinte chai",
    ]),
    ("kaj_reseller", [
        "ki vabe","kivabe","কিভাবে","ji","জী","job dorkar","জবের খুব দরকার","kaj korte chai","guideline","guide den","hello kaj","kaj resume","kivabe kaj korbo","কিভাবে কাজ করবো","kothay kaj","কোথায় কাজ","kivabe shuru","কিভাবে শুরু","kaj korte cai","kaj korte. cai","korte cai","kaj cai","i want to work","want to work","i want work","work korte","kaj korbo","কাজ করবো", "কাজ করতে চাই", "kaj chai", "কাজ চাই",
        "reseller", "রিসেলার", "reselling", "রিসেলিং", "riselin",
        "আয় করতে", "income", "ইনকাম", "interested", "আগ্রহী",
        "কাজটা কি", "kajta ki", "কি কাজ", "ki kaj", "link dan",
        "লিংক দেন", "link din", "লিংক দিন", "link", "লিংক",
        "শুরু করতে চাই", "shuru korte chai",
    ]),
    ("who_are_you", ["tumi ki ai","আপনি কি ai","তুমি কি ai","robot naki","মানুষ নাকি","bot naki"]),
    ("thanks", ["ok","hmm","acha","আচ্ছা","thank you","thanks","ধন্যবাদ","dhonnobad","শুকরিয়া"]),
    ("smalltalk", [
        "কেমন আছেন", "kemon achen", "kemon asen", "kamon asen", "kamon achen", "কেমন আছো", "kemon acho",
        "how are you","how r you","ki koren","কি করেন","ki korcho", "কি খবর", "ki khobor", "ভালো আছেন", "bhalo achen",
        "আপনার নাম কি", "apnar nam ki", "কে আপনি", "ke apni", "শুভ সকাল", "শুভ রাত্রি", "good morning",
        "good night", "আল্লাহ হাফেজ", "allah hafez", "bye", "বিদায়",
    ]),
    ("greeting", [
        "assalamu", "আসসালামু", "salam", "সালাম", "hello", "হ্যালো",
        "hi", "হাই", "hey", "kamon aso", "কেমন আছো", "কেমন আছেন",
    ]),
]


def detect_intent(text, has_image=False):
    """Return the intent name for a customer message.

    has_image=True means the customer sent a screenshot/photo.
    A screenshot with no (or unclear) text is its own intent.
    """
    lowered = (text or "").strip().lower()

    if lowered:
        for intent, keywords in _INTENT_KEYWORDS:
            for word in keywords:
                if word in lowered:
                    # Short greeting words ("hi") must not match
                    # inside other words ("this", "chhi").
                    if len(word) <= 2 and lowered not in (word, word + "!"):
                        continue
                    return intent

    if has_image:
        return "screenshot"
    if not lowered:
        return "screenshot" if has_image else "unknown"
    return "unknown"


# ------------------------------------------------------------
#  REPLIES — human, warm, short. Links only where they help.
# ------------------------------------------------------------
_REPLIES = {
    "who_are_you": "আমি TawZoon টিম থেকে বলছি, আপনাকে সাহায্য করার জন্যই আছি। 😊 বলুন, কি জানতে চাচ্ছেন?",
    "thanks": "আপনাকেও অনেক ধন্যবাদ। 😊 আর কিছু জানতে চাইলে বলবেন, আমি আছি।",
    "smalltalk": (
        "আমি ভালো আছি, আলহামদুলিল্লাহ। 😊 আপনি কেমন আছেন? "
        "আজ আপনাকে কিভাবে সাহায্য করতে পারি বলুন।"
    ),
    "greeting": (
        "TawZoon-এ স্বাগতম।\n"
        "আপনি কি আমাদের রিসেলিং কাজ সম্পর্কে জানতে চাচ্ছেন? "
        "বলুন, আমি বুঝিয়ে দিচ্ছি।"
    ),
    "kaj_reseller": (
        "অবশ্যই, বলছি। 😊 TawZoon একটা রিসেলিং অ্যাপ — এখানে আপনি "
        "রিসেলিং করে আয় করতে পারবেন, আবার আপনার রেফারেন্সে কেউ "
        "যোগ দিলে রেফারেন্স ইনকাম-ও করতে পারবেন।\n\n"
        + LINKS_BLOCK
        + "\n\nকোনো জায়গায় আটকে গেলে আমাকে বলবেন, বুঝিয়ে দেব।"
    ),
    "moderator": (
        "আপাতত মডারেটর লাগতেছে না, তবে লাগলে অবশ্যই আপনাকে জানাবো। "
        "এর মধ্যে চাইলে রিসেলিং বা রেফারেন্স ইনকাম শুরু করতে পারেন — "
        "TawZoon অ্যাপে রিসেলিং করে আয় করা যায়, আর আপনার রেফারেন্সে "
        "কেউ যোগ দিলে সেখান থেকেও ইনকাম হয়।\n\n"
        + LINKS_BLOCK
    ),
    "salary": (
        "একটা বিষয় পরিষ্কার করে বলি — এটা ফিক্সড স্যালারির চাকরি না। "
        "TawZoon একটা রিসেলিং অ্যাপ। এখানে রিসেলিং করে আয় করতে "
        "পারবেন, আর আপনার রেফারেন্সে কেউ যোগ দিলে রেফারেন্স "
        "ইনকামও হবে। যত কাজ করবেন, আয় তত বাড়বে।\n\n"
        + LINKS_BLOCK
    ),
    "registration_help": (
        "সমস্যা নাই, সহজ করে বলছি। 😊 প্রথমে এই লিংক থেকে অ্যাকাউন্ট "
        "তৈরি করুন:\n"
        f"📝 {REGISTER_LINK}\n\n"
        "তারপর অ্যাপটা ডাউনলোড করে নিন:\n"
        f"📥 {DOWNLOAD_LINK}\n\n"
        "আর পুরো প্রসেসটা এই ছোট্ট গাইড ভিডিওতে দেখানো আছে, দেখে নিলে "
        "একদম পরিষ্কার হয়ে যাবে:\n"
        f"🎬 {GUIDE_LINK}\n\n"
        "কোন ধাপে আটকে গেলে স্ক্রিনশট পাঠাবেন, আমি দেখে বুঝিয়ে দেব।"
    ),
    "download_help": (
        "আচ্ছা, অ্যাপটা এই লিংক থেকে ডাউনলোড করুন:\n"
        f"📥 {DOWNLOAD_LINK}\n\n"
        "ডাউনলোডের পর অ্যাকাউন্ট না থাকলে এখান থেকে খুলে নিন:\n"
        f"📝 {REGISTER_LINK}\n\n"
        "আর গাইড ভিডিওটা দেখলে পুরোটা বুঝে যাবেন:\n"
        f"🎬 {GUIDE_LINK}\n\n"
        "এরপরও ডাউনলোড না হলে কোন জায়গায় আটকাচ্ছে স্ক্রিনশট পাঠাবেন, "
        "দেখে বলছি।"
    ),
    "reference": (
        "হ্যাঁ, রেফারেন্স ইনকাম-এর সুযোগ আছে। 😊 আপনার রেফারেন্সে "
        "কেউ TawZoon-এ যোগ দিয়ে কাজ করলে সেখান থেকে আপনি ইনকাম "
        "পাবেন। রেফারেল পেজে আপনার কোড, শেয়ার লিংক আর রেফারেল "
        "ইনকাম দেখতে পারবেন।\n\n"
        + LINKS_BLOCK
    ),
    "team": (
        "হ্যাঁ, আমাদের টিম হিসেবেও কাজ করতে পারবেন। 😊 এখন রিসেলার "
        "হিসেবে নিয়োগ চলতেছে — রিসেলিং, রেফারেন্স ইনকাম আর টিম "
        "হিসেবে কাজ, সবই এখন চলমান। শুরু করতে অ্যাকাউন্ট খুলুন:\n\n"
        + LINKS_BLOCK
    ),
    "money": (
        "না, এক টাকাও লাগবে না, অগ্রিমও নেওয়া হয় না। 😊 শুধু একটা "
        "নিয়ম আছে — অর্ডার করার পর কাস্টমার যদি প্রোডাক্টটা না নেয়, "
        "তাহলে ওই প্রোডাক্টের ডেলিভারি চার্জটা আপনাকে বহন করতে হবে, "
        "কোম্পানি বহন করবে না। এছাড়া ক্যারিয়ার হিসেবে কাজ করে ভালো "
        "ইনকাম করতে পারবেন।\n\n"
        + LINKS_BLOCK
    ),
    "product_price": PRODUCT_FALLBACK_REPLY,
    "screenshot": PRODUCT_FALLBACK_REPLY,
    "dashboard_help": (
        "ড্যাশবোর্ডে আপনার ব্যালেন্স, মোট কমিশন, মোট উত্তোলন আর "
        "পেন্ডিং উত্তোলন দেখতে পারবেন। ওখান থেকেই অর্ডার, কার্ট, "
        "কোর্স, ক্যাম্পেইন, রেফারেল আর টাকা উত্তোলনে যেতে পারবেন।"
    ),
    "orders_tracking": (
        "অর্ডারস পেজে গেলে পেন্ডিং, প্রসেসিং, শিপড, ডেলিভারড, "
        "ক্যানসেলড আর রিটার্নড — সব অবস্থার অর্ডার আলাদা করে "
        "দেখতে পারবেন। স্ট্যাটাস, তারিখ বা সার্চ দিয়ে খুঁজলেই "
        "আপনার অর্ডারের বর্তমান অবস্থা বুঝতে পারবেন।"
    ),
    "cart_checkout": (
        "কার্টে প্রোডাক্টের সেল প্রাইস বদলাতে, পরিমাণ বাড়াতে-কমাতে "
        "আর প্রফিটের হিসাব দেখতে পারবেন, চাইলে আইটেম সরাতেও "
        "পারবেন। চেকআউটে কাস্টমারের নাম, মোবাইল, ঠিকানা, জেলা, "
        "থানা আর ডেলিভারির ধরন দিতে হয়; অগ্রিম ডেলিভারি চার্জ "
        "আর প্রফিটের হিসাব চেকআউটেই দেখানো থাকে।"
    ),
    "balance_income": (
        "ড্যাশবোর্ডে ব্যালেন্স দেখতে পারবেন, আর ইনকাম হিস্ট্রিতে "
        "কবে কত যোগ বা কাটা হয়েছে তার হিসাব থাকবে। ব্যালেন্স "
        "যোগ করতে অ্যাড ব্যালেন্স থেকে বিকাশ, নগদ বা নেক্সাস পে "
        "বেছে ট্রানজেকশন আইডি দিতে হয়।"
    ),
    "courses_help": (
        "কোর্সেস অংশে অ্যাকাউন্ট খোলা, অ্যাপ ইনস্টল, অর্ডার করা "
        "আর প্রোডাক্ট শেয়ার — এই গাইড ভিডিওগুলো আছে। কোনটা "
        "দেখা শেষ হয়েছে, অগ্রগতিও ওখানে দেখতে পারবেন।"
    ),
    "campaign_video": (
        "ক্যাম্পেইনস অংশে ভিডিও জেনারেটর দিয়ে প্রোডাক্টের ভিডিও "
        "বানিয়ে প্রিভিউ দেখতে পারবেন, আর পোস্টার জেনারেটরে "
        "টেমপ্লেট বেছে ক্যাম্পেইন পোস্টারও বানাতে পারবেন।"
    ),
    "notifications_help": (
        "নোটিফিকেশন পেজে সব নোটিশ একসাথে দেখতে পারবেন, চাইলে "
        "সব পড়া হয়েছে বলে চিহ্নিতও করতে পারবেন। পুরোনো নোটিশ "
        "কিছুদিন পর নিজে থেকেই মুছে যায়।"
    ),
    "profile_account": (
        "প্রোফাইল থেকে নিজের তথ্য বদলাতে আর পাসওয়ার্ড পরিবর্তন "
        "করতে পারবেন। লগইন হিস্ট্রিতে কোন ডিভাইসে লগইন আছে "
        "দেখা যায়, চাইলে অন্য ডিভাইসগুলো থেকে লগআউটও করা যায়।"
    ),
    "create_website": (
        "ক্রিয়েট ওয়েবসাইট অংশ থেকে নিজের শপের নাম, যোগাযোগের "
        "তথ্য আর থিমের রং বদলাতে পারবেন। ওখান থেকে শপের লিংক "
        "কপি করে শেয়ার করা আর শপটা দেখে নেওয়াও যায়।"
    ),
    "home_shop": (
        "হোমে সার্চ আর ক্যাটাগরি দিয়ে প্রোডাক্ট খুঁজতে পারবেন। "
        "প্রোডাক্ট কার্ডে পাইকারি দাম, সেল প্রাইস আর প্রফিট "
        "দেখা যায়; কোড কপি, উইশলিস্টে রাখা, পোস্ট কপি আর "
        "ছবি ডাউনলোডও করা যায়।"
    ),
    "product_page": (
        "প্রোডাক্ট পেজে আগে সাইজ বেছে নিতে হয়, তারপর কার্টে "
        "যোগ বা অর্ডার করা যায়। ওখানে দাম, প্রফিট, স্টক, "
        "ডেলিভারি চার্জ আর রিটার্নের তথ্যও দেখানো থাকে।"
    ),
    "support_help": (
        "হেল্প বা সাপোর্ট অংশে সাধারণ জিজ্ঞাসার উত্তর পাবেন। "
        "ওখানে সমাধান না পেলে এখানে লিখে জানান, আমরা দেখে "
        "বুঝিয়ে দেব।"
    ),
    "human_handoff": HANDOFF_REPLY,
    "withdraw": (
        "ড্যাশবোর্ড থেকে টাকা উত্তোলনে যান। সেখানে উত্তোলনযোগ্য "
        "ব্যালেন্স দেখে বিকাশ বা নগদ বেছে ক্যাশ আউট বা সেন্ড মানি "
        "করতে পারবেন, আর আগের উত্তোলনের হিস্ট্রিও দেখতে পারবেন।"
    ),
    "product_buy": PRODUCT_FALLBACK_REPLY,
    "marketing": (
        "অ্যাপের ভিতরে ড্যাশবোর্ড → মার্কেটিং অংশে যান, আর কোর্সেসের "
        "প্রোডাক্ট শেয়ার ভিডিওটা দেখুন। প্রোডাক্টের ছবি/লিংক নিজের "
        "ফেসবুক প্রোফাইল আর পরিচিতদের কাছে শেয়ার করুন — কেউ অর্ডার "
        "করলে কমিশন আপনার। কোনো জায়গায় আটকালে স্ক্রিনশট পাঠাবেন।"
    ),
    "app_help": (
        "সমস্যা নাই, সহজ করে বলছি। 😊 অ্যাপের উপরে ডান পাশে আপনার "
        "প্রোফাইল ছবিতে ক্লিক করে অ্যাকাউন্টে লগইন করুন, তারপর "
        "ড্যাশবোর্ডে যান। ড্যাশবোর্ডে ‘কোর্সেস’-এ ক্লিক করলেই "
        "রিসেলিংয়ের সব ভিডিও গাইডলাইন পাবেন — অ্যাকাউন্ট খোলা, "
        "অ্যাপ ইনস্টল, অর্ডার করা আর প্রোডাক্ট শেয়ার, সব দেখানো আছে। "
        "ভিডিওগুলো দেখলেই ইনশাআল্লাহ ইনকাম শুরু হয়ে যাবে। কোনো "
        "সমস্যা থাকলে অবশ্যই জানাবেন, আমরা হেল্প করার চেষ্টা করবো।"
    ),
    "emergency": HANDOFF_REPLY,
    "unknown": "বুঝতে পেরেছি। 😊 রিসেলিং কাজটা শুরু করতে চাইলে আমি ধাপে ধাপে বুঝিয়ে দিচ্ছি — কোন জায়গা থেকে শুরু করব বলুন তো?",
}


def faq_reply(text, has_image=False):
    """Reply for a message from intent rules. Never returns None."""
    intent = detect_intent(text, has_image=has_image)
    return _REPLIES[intent]


def intent_reply(intent):
    """Reply text for a known intent name."""
    return _REPLIES.get(intent, _REPLIES["unknown"])
# Reseller panel: dashboard, orders, cart, balance, withdraw, referral, courses, campaigns video, notifications, support.
