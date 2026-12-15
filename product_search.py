# ============================================================
#  TawZoon live product search (WhatsApp bot, 15 Dec 2026)
#
#  IMPORTANT / truthful scope:
#  On 2026-12-15 no verified public TawZoon product API or
#  stable product-URL pattern was found from the public page.
#  Therefore this module does NOT invent product links.
#
#  When the real live endpoint is verified, set ONE env var on
#  Railway (no code change needed):
#    TAWZOON_PRODUCT_CATALOG_URL=<verified JSON catalog URL>
#  or
#    TAWZOON_PRODUCT_SEARCH_URL=<verified JSON search URL>
#       (may contain {query} and/or {sku} placeholders)
#
#  Accepted JSON shapes: a list of products, or a dict with
#  products/items/data/results containing such a list.
#  Product fields recognised: name/title, sku/code/id,
#  price/sale_price/regular_price, stock/quantity/in_stock,
#  url/link/product_url. A reply link is sent ONLY if the
#  live record itself contains that link.
# ============================================================
import os
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import quote

import requests

TAWZOON_SITE = "https://tawzoon.ai.studio/"

FALLBACK_REPLY = (
    "একটু অপেক্ষা করুন। এই ওয়েবসাইটে ঢুকে উপরে সার্চ আইকনে "
    "প্রোডাক্টের ছবি দিয়ে সার্চ করে সব ডিটেইলস দেখতে পারবেন:\n"
    + TAWZOON_SITE
)

_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# Common Banglish/Bangla product words -> one normal form.
_SYNONYMS = {
    "হুডি": "hoodie", "হুডী": "hoodie",
    "শার্ট": "shirt", "সার্ট": "shirt",
    "প্যান্ট": "pant", "ট্রাউজার": "trouser",
    "জ্যাকেট": "jacket", "জেকেট": "jacket",
    "পাঞ্জাবি": "panjabi", "পাঞ্জাবী": "panjabi",
    "শাড়ি": "saree", "শারি": "saree",
    "থ্রি": "three", "পিস": "piece", "পিছ": "piece",
    "প্রিমিয়াম": "premium", "সলিড": "solid",
    "কনট্রাস্ট": "contrast", "কালো": "black", "সাদা": "white",
    "লাল": "red", "নীল": "blue", "সবুজ": "green",
}
_FILLER = {
    "dam", "koto", "price", "product", "products", "kinbo", "kinte",
    "chai", "nibo", "nite", "eta", "etar", "tar", "ta", "ti", "please",
    "plz", "den", "din", "link", "ache", "ase", "ki", "kina",
    "দাম", "কত", "প্রোডাক্ট", "পণ্য", "কিনব", "কিনতে", "চাই", "নিব",
    "নিতে", "এটা", "এটার", "টা", "টি", "দেন", "দিন", "লিংক", "আছে",
    "কি", "কিনা", "মূল্য", "প্রাইস",
}


def normalize(value):
    """Normalise Bangla/English/Banglish text for matching."""
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.translate(_BANGLA_DIGITS).lower()
    text = re.sub(r"sku\s*[-:#]?\s*", "sku ", text)
    text = re.sub(r"[^\w\u0980-\u09ff]+", " ", text, flags=re.UNICODE)
    words = [_SYNONYMS.get(w, w) for w in text.split()]
    return " ".join(words).strip()


def extract_sku(text):
    """Return a likely SKU/code from text, else ''."""
    raw = str(text or "").translate(_BANGLA_DIGITS)
    m = re.search(r"(?i)\bsku\s*[-:#]?\s*([a-z0-9][a-z0-9\-]{2,})\b", raw)
    if m:
        return m.group(1).upper()
    # A bare 4-7 digit code is treated as a possible SKU only
    # when the whole message is basically that code.
    cleaned = re.sub(r"(?i)\b(dam|koto|price|product|eta|tar|ta|দাম|কত|প্রোডাক্ট|এটার|টা)\b", " ", raw)
    m = re.fullmatch(r"\s*(\d{4,7})\s*", cleaned)
    return m.group(1) if m else ""


def clean_product_query(text):
    """Strip buy/price filler, leaving the product name/SKU."""
    sku = extract_sku(text)
    if sku:
        return sku
    words = [w for w in normalize(text).split() if w not in _FILLER]
    return " ".join(words).strip()


def is_likely_product_query(text, has_image=False):
    if has_image:
        return True
    low = normalize(text)
    if extract_sku(text):
        return True
    cues = ("dam", "price", "kinbo", "kinte", "nite chai", "nibo",
            "product", "দাম", "কিনব", "কিনতে", "নিতে চাই", "প্রোডাক্ট", "পণ্য")
    if any(c in low for c in cues):
        return bool(clean_product_query(text)) or True
    # A short name-like message (2-6 words, no question/work words)
    # is tried against the live catalog; no match = no reply change
    # unless it also had a buy/price cue (handled by caller).
    words = low.split()
    blocked = {"kaj", "কাজ", "hello", "হ্যালো", "salam", "সালাম",
               "dashboard", "ড্যাশবোর্ড", "order", "অর্ডার", "balance",
               "ব্যালেন্স", "withdraw", "moderator", "মডারেটর"}
    return 2 <= len(words) <= 6 and not (set(words) & blocked)


def _product_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("products", "items", "data", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = _product_list(value)
                if nested:
                    return nested
    return []


def _field(product, *names):
    for name in names:
        value = product.get(name)
        if value not in (None, ""):
            return value
    return None


def normalise_product(product):
    if not isinstance(product, dict):
        return None
    name = _field(product, "name", "title", "product_name")
    sku = _field(product, "sku", "code", "product_code", "id")
    if not name and not sku:
        return None
    return {
        "name": str(name or "").strip(),
        "sku": str(sku or "").strip(),
        "price": _field(product, "sale_price", "price", "regular_price"),
        "stock": _field(product, "stock", "quantity", "in_stock"),
        "url": str(_field(product, "url", "link", "product_url") or "").strip(),
    }


def fetch_catalog(query=""):
    """Fetch the verified live catalog/search JSON, if configured.

    Returns [] when no verified endpoint is configured or the
    fetch fails — the caller then uses the safe site fallback.
    """
    search_url = (os.getenv("TAWZOON_PRODUCT_SEARCH_URL") or "").strip()
    catalog_url = (os.getenv("TAWZOON_PRODUCT_CATALOG_URL") or "").strip()
    url = ""
    if search_url:
        url = (search_url.replace("{query}", quote(query or ""))
               .replace("{sku}", quote(extract_sku(query) or query or "")))
    elif catalog_url:
        url = catalog_url
    if not url:
        return []
    try:
        response = requests.get(url, timeout=8,
                                headers={"Accept": "application/json"})
        if response.status_code != 200:
            return []
        products = [normalise_product(p) for p in _product_list(response.json())]
        return [p for p in products if p]
    except (requests.RequestException, ValueError):
        return []


def search_products(query, catalog=None):
    """Exact SKU/name match first; conservative fuzzy last.

    Returns one product dict or None. Never guesses a link:
    the returned product carries a URL only if live data had one.
    """
    cleaned = clean_product_query(query)
    if not cleaned:
        return None
    products = catalog if catalog is not None else fetch_catalog(cleaned)
    products = [normalise_product(p) if not _is_normalised(p) else p
                for p in (products or [])]
    products = [p for p in products if p]
    if not products:
        return None

    sku = extract_sku(query) or (cleaned.upper() if re.fullmatch(r"[A-Za-z0-9\-]{4,}", cleaned) else "")
    if sku:
        for product in products:
            if normalize(product["sku"]).replace(" ", "") == normalize(sku).replace(" ", ""):
                return product

    wanted = normalize(cleaned)
    for product in products:  # exact name
        if normalize(product["name"]) == wanted:
            return product

    wanted_words = set(wanted.split())
    subset = [p for p in products
              if wanted_words and wanted_words <= set(normalize(p["name"]).split())]
    if len(subset) == 1:
        return subset[0]

    scored = sorted(
        ((SequenceMatcher(None, wanted, normalize(p["name"])).ratio(), p)
         for p in products),
        key=lambda item: item[0], reverse=True)
    if scored and scored[0][0] >= 0.92:
        if len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05:
            return scored[0][1]
    return None


def _is_normalised(product):
    return isinstance(product, dict) and "url" in product and "sku" in product


def format_product_reply(product):
    """Exact-info reply built only from live product fields."""
    if not product:
        return FALLBACK_REPLY
    bits = []
    if product.get("name"):
        bits.append(product["name"])
    if product.get("sku"):
        bits.append(f"কোড: {product['sku']}")
    first = "প্রোডাক্টটা পেয়েছি: " + ", ".join(bits) + "।"
    details = []
    if product.get("price") not in (None, ""):
        details.append(f"দাম: {product['price']} টাকা")
    stock = product.get("stock")
    if stock not in (None, ""):
        if isinstance(stock, bool):
            details.append("স্টক আছে" if stock else "স্টক শেষ")
        else:
            details.append(f"স্টক: {stock}")
    reply = first
    if details:
        reply += " " + ", ".join(details) + "।"
    if product.get("url"):
        reply += "\n" + product["url"]
    else:
        reply += "\n" + TAWZOON_SITE
    return reply


def search_live_product(query, catalog=None):
    """Search live data; return product dict or None."""
    return search_products(query, catalog=catalog)
