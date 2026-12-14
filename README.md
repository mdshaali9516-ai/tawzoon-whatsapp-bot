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

