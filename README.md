# RajneetiKhabar — Daily Politics Reels

Separate repo for the politics page **@rajneetikhabar**. The tech page (@techkhabar.ai) stays in
its own repo `news-reels.zip` — changes here never affect it, and the other way round.

Every morning (about 06:07 IST, 50 minutes after the tech page) this repo:

1. Reads Google News + 9 national news sites and picks the **5 most covered India politics stories**
   (a story needs **3+ different outlets**).
2. Writes 6 Hindi scripts with Gemini (1 roundup + 5 stories) under strict neutrality rules
   (`writer_rules` in `config/politics.yaml`).
3. Runs a **second Gemini neutrality check** on every script. Any problem → the video is flagged
   and is **never auto-posted**; Telegram shows the reasons.
4. Adds **full-screen photos** from Wikipedia/Wikimedia Commons only (free licences, credit on slide).
5. Records the Hindi voice, makes 6 videos and sends them to the same Telegram chat as the tech page,
   around 7:00–7:30 AM. Messages start with "RajneetiKhabar".
6. At 8:00, 9:00, 12:30, 15:30, 18:30, 21:00: reminder, or auto-post when `auto_post: true`.

## Setup (once)

### 1. Create the repo
github.com → **+ → New repository** → name `rajneetikhabar-reels` → **Public** → Create.
Click **uploading an existing file**, unzip `rajneetikhabar-reels.zip` and drag **everything inside it**
(including the `.github` folder) into the page → **Commit changes**.
Check that `.github/workflows` is there.

### 2. Secrets — Settings → Secrets and variables → Actions
Copy the same values you used in the tech repo (GitHub never shows old secret values; get them from
where you saved them, or create new ones):

| Secret | Value |
|---|---|
| `GEMINI_API_KEY` | same as tech repo |
| `AZURE_SPEECH_KEY` | same as tech repo |
| `TELEGRAM_BOT_TOKEN` | same as tech repo |
| `TELEGRAM_CHAT_ID` | same as tech repo |
| `IG_ACCESS_TOKEN` | same system-user token (newsreel-bot) |
| `IG_USER_ID` | the **RajneetiKhabar** Instagram id (starts with 1784) — NOT the tech page's id |

**Variables** tab: `AZURE_SPEECH_REGION` = `centralindia`.

### 3. Test
Actions → **Check setup** → Run workflow. Then Actions → **Daily news reels (RajneetiKhabar)** →
Run workflow → tick **test mode** → sample videos arrive on Telegram marked "TEST" (never posted).

### 4. First real run
Same workflow, test mode **unticked**. About 20–30 min. The report shows
"Slide photos: X of Y slides" and any "Check before posting" items.

### 5. Turn on auto-posting
After 1–2 days of good videos, set `auto_post: true` in `config/politics.yaml`.

## Instagram account id
developers.facebook.com/tools/explorer → paste the token →
`GET me/accounts?fields=name,instagram_business_account` → copy the id under RajneetiKhabar.

## Notes
- Gemini and Azure free limits are **shared** with the tech repo (same keys). The runs are 50 min
  apart; both wait and retry on limits. If Azure's monthly free voice runs out, Kokoro is used.
- Test runs are never posted and never change the story history.
- Elections: consider pausing around polling days and check the Election Commission's current
  rules on exit polls and the silence period.
- Offline tests: `python tests/test_politics.py` and `python tests/test_offline.py`.
