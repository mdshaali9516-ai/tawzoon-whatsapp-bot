# TawZoon WhatsApp Bot

Separate from the Messenger bot — do not mix the two apps/services.
Number +880 1337-176925, coexistence (WhatsApp Business app + Cloud API).
Meta app: TawZoon Chat Bot (1180138184421324). WABA: 1598813264615018.
Phone Number ID: 939894912539389.

Reply rules are the same as Messenger: short Bangla, Hello Sir/Ma'am,
never customer name, full salam answer only if greeted first, 3 clean
links on work interest, owner manual reply pauses bot 1 minute in that
chat only, human handoff pauses, product buyers get WhatsApp number.

## Deploy (not done yet)
1. New GitHub repo (e.g. tawzoon-whatsapp-bot), upload these files.
2. Railway: New Project -> Deploy from GitHub repo (separate service,
   never the Messenger service).
3. Railway Variables: paste VERIFY_TOKEN (choose any secret word),
   WHATSAPP_TOKEN (permanent/system-user token from Meta — Sha Ali
   pastes himself, never in chat), PHONE_NUMBER_ID, AI keys
   (GEMINI_API_KEY etc. — same keys may be reused).
4. Railway Settings -> Networking -> Generate Domain.
5. Meta app -> WhatsApp -> Configuration -> Webhook:
   Callback URL = https://<railway-domain>/webhook
   Verify token = same VERIFY_TOKEN. Verify and save.
6. Subscribe webhook fields: messages, smb_message_echoes
   (and message_echoes if shown).
7. Live test from another phone: hello, kaj korte chai, ki vabe,
   pai nai, order kivabe, moderator, malik ke, product kinbo,
   Assalamualaikum, screenshot. Then owner manual reply -> bot
   silent 1 minute in that chat -> resumes. Check other chat still
   replies during pause.

## Local test
python3 test_whatsapp_bot.py


## Product search (15 Dec 2026)
`product_search.py` searches live TawZoon product data by exact
name/SKU (image: Gemini vision extracts name/SKU first, then the
live catalog must match). No verified public product endpoint/URL
pattern was found on 2026-12-15, so no product link is invented.
When verified, set `TAWZOON_PRODUCT_CATALOG_URL` (JSON catalog) or
`TAWZOON_PRODUCT_SEARCH_URL` (JSON search, `{query}`/`{sku}`
placeholders) on Railway. Until then product queries safely fall
back to https://tawzoon.ai.studio/ search/camera guidance.
WhatsApp replies never contain a contact number.

## Live product search training (2026-12-15)

Public TawZoon endpoints found from the public site JS only
(no AI Studio, no login, no secrets) and verified live 2026-12-15:

- `GET /api/public/products/{SKU-or-plain-digits}` — exact product.
  `SKU-19772` and `19772` both return Pure Cotton full Sleeve Check
  Shirt, 650 taka, in stock, sizes M/L/XL. `SKU-32633` returns
  Premium Stylish North Face Hoodie, 800 taka. `SKU-999999` returns
  HTTP 404, so the bot replies the code was not found.
- `GET /api/public/products?search={name}&page=1&limit=200` — broad
  name search; the bot claims a product only on exact/unique name
  match, never the first broad result.
- `POST /api/public/visual-search` with
  `{"imageBase64": "data:image/...;base64,...", "mimeType": ...}` —
  customer product picture. Verified with the SKU-32633 hoodie
  photo: top match SKU-32633, score 99, exact. Bot claims a match
  only when `isExactMatch` or score >= 85 (same as the website);
  similar-only results fall back to home search/camera guidance.
- Exact product link sent: `https://tawzoon.ai.studio/?product=SKU-...`
  (opens that product inside TawZoon). Product/profile replies never
  carry extra work links.
- Section one-click links: home/all products/categories/favourites
  `https://tawzoon.ai.studio/`, register `/register`, login `/login`,
  dashboard (balance, withdraw, income history, notifications,
  courses, campaign/video, create website, referral,
  profile/password, help) `/dashboard`, orders/tracking `/orders`,
  cart `/cart`, download `/download`.
- "Ki ki product ache" -> home link. Products + work -> home link
  first, then download/register/guide links.
- Full salam reply starts with "ওয়ালাইকুমুস সালাম ওয়া রাহমাতুল্লাহ";
  owner is শা আলী (no H).

Local tests: `python3 test_whatsapp_bot.py` (61 checks).
Status 2026-12-15: local code + tests done, NOT deployed/uploaded
yet. Remaining: deploy with owner approval, then live WhatsApp test
from another number (salam, hello, work links, pai nai, products,
products+work, SKU-19772, 19772, name, invalid SKU-999999, product
picture, every section link, profile no extra links, owner name,
human handoff, owner pause + other chat). Messenger bot untouched.
