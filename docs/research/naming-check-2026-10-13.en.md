[中文原版](naming-check-2026-10-13.md) · English
# Naming Check for the Open-Source Public-Sentiment Listening Tool — Earshot / Murmur / EchoWatch

- Date: 2026-10-13 (EDT)
- Project positioning: an open-source public-sentiment/social listening system, a GitHub funnel project, tagline "The open-source listening system your AI agent can call"
- Check scope: GitHub (under HUIIIM + same names site-wide), npm, PyPI, trademark rough screen (public web + USPTO-record mirror sites TrademarkElite/Furm), in-category name collisions
- Method note: read-only checks throughout. GitHub via the official API (`gh.py`); npm/PyPI via the official registry JSON endpoints; for trademarks, **no attorney-grade full USPTO TESS search was done** — only a public-web rough screen (including USPTO-record mirrors); the conclusion level is "rough screen", and a professional search round is recommended before the official release.
- Data point: measured live on 2026-10-13.

---

## 1. Comparison Table (three names × five checks)

| Check item | Earshot | Murmur | EchoWatch |
|---|---|---|---|
| 1a. GitHub `HUIIIM/<name>` | ✅ Available (404) | ✅ Available (404) | ✅ Available (404) |
| 1b. GitHub same names site-wide | ⚠️ Strong collision: `pykeio/earshot` 214★ and active (voice activity detection, still pushing in 2026-08); `EnvelopSound/Earshot` 73★ (audio-stream transcoding, still active in 2026-10); `wiringai/mod_earshot` 61★ (AI voice agent); 203 repositories match `earshot in:name` in total | ❌ Severe collision: **2,783** repositories match `murmur in:name` in total; the MurmurHash family (several high-star murmur3 repos) owns developer mindshare; `Kieirra/murmure` 1,107★ and active (speech-to-text) | ✅ Basically clean: only 20 repositories match `echowatch in:name`, all ≤1★ (including 1 OSINT hobbyist repo `PacificZenA/EchoWatch` 1★ and several student/practice projects); no influential project with the same name |
| 2. npm (lowercase name) | ✅ Not taken (404) | ❌ Taken: `murmur` = a Murmur3 hash library, published in 2013, v0.0.2, roughly 188 downloads in the last month (dated, but the name is taken) | ✅ Not taken (404) |
| 3. PyPI | ❌ Taken and active: `earshot` v1.2.2 = "Ridiculously fast & accurate voice activity detection", the same project as GitHub `pykeio/earshot`, with a new release as recent as 2026-08-19, on the rise | ❌ Taken: `Murmur` = a murmur hash library, v0.1.3, last released in 2009 (a zombie squat, but under PyPI rules the name is simply taken) | ✅ Not taken (404) |
| 4. Trademark rough screen (US) | ⚠️ History exists, no live mark (rough-screen conclusion): Evzdrop, Inc.'s EARSHOT registration (Reg. 4565398, social-media/real-time-feedback software, Class 9) went DEAD in 2021 and is unrevivable; Auril AI, LLC's EARSHOT application (Serial 98567315, Class 42 SaaS) was abandoned on 2025-03-31; a 2002 music-recording mark has been cancelled. Note: what Evzdrop built back then was precisely "social-media real-time feedback/listening" software — the same name has genuinely been used in this category before | ⚠️ A live mark + strong prior use: MURMUR has a **current registration** (MDApproved LLC, Reg. 6875112, registered 2022, medical-professional forum/communication services); there is also Murmur Co. (a SaaS company holding its own trademark portfolio); historically multiple MURMUR applications by Rex Technologies, Sony Music, and others (mostly abandoned). More importantly, at the common-law level: **the server of the open-source voice software Mumble is called Murmur** — overwhelming prior use in the developer community | ✅ The rough screen found no USPTO record for ECHOWATCH (this round's web rough screen found no same-name registration/application). Residual watch item: the name contains ECHO — Amazon's ECHO trademark portfolio is aggressively enforced (it opposed ECHOSKY and won), which makes this a long-term watch item rather than a current obstacle; there is also an Indian dropship no-name "EchoWatch Pro" smartwatch (consumer electronics, different category, low distinctiveness) |
| 5. In-category collisions (Harken / OpenMagpie / Radar / SignalScout / Obsei / Awario / Brand24) | No sound/shape confusion. Semantic level only: Earshot and Harken are both "hearing" concept words and both lean archaic — if they appear side by side, the positioning narratives are somewhat close, but that does not constitute name confusion | No sound/shape confusion with the listed projects; the real confusion source is outside the category (Mumble/MurmurHash) | No direct confusion. Suffix level only: `Watch` is a generic suffix in this category (the category leader Brandwatch uses it too); EchoWatch and Brandwatch have different prefixes (Echo vs Brand), so confusion risk is low; and "Watch = listening/monitoring" is a category-consensus word, which actually lowers education cost |

---

## 2. Verdicts, Name by Name

### Earshot — the best brand feel, with half its channels taken
- Strengths: precise semantics ("within earshot" = within hearing range, a seamless fit with the listening positioning); short, memorable, visual; npm available; the US trademark rough screen found no live mark.
- Fatal flaw: **PyPI is taken dead by an active project** — `pykeio/earshot` (GitHub 214★ + the same-name PyPI package) does voice activity detection and was still releasing densely in 2026. If this project later ships a Python package, `pip install earshot` would install someone else's library; and the first screen of GitHub search results for "earshot" is all audio/AI-voice projects, so SEO and discoverability would compete head-on with a rising project in the same field.
- Verdict: **Usable as a GitHub repository name, but with an incomplete package channel + a same-field collision — "usable with a wound".**

### Murmur — all three lines blocked, no
- npm taken (hash library), PyPI taken (a 2009 zombie package), 2,783 same-name GitHub repositories, MurmurHash owns the word's meaning, Mumble's server is natively named Murmur, a current US registered trademark exists (communication services), and Murmur Co. is an operating SaaS company.
- The semantics are also wrong: murmur = a low whisper / background noise — the thing listening is supposed to **filter out**, not the "hear the signal clearly" the product sells.
- Verdict: **No. Excluded.**

### EchoWatch — all channels open, the lightest collision
- Available under HUIIIM; both the npm and PyPI channels are **unoccupied** — the only one of the three with all channels open.
- Same-name GitHub repos: only 20, all ≤1★ small repos, none a brand threat; the trademark rough screen found no same-name record.
- Brand feel: Echo (the internet's echo) + Watch (continuous listening) — a direct match to the positioning that a developer gets in one second; less literary than Earshot, but more "tool-like", and a better fit for the callable-by-agents infrastructure narrative.
- Residual risks (not obstacles): ① long-term trademark watching on the ECHO prefix (Amazon's ECHO portfolio); ② a single-star same-name OSINT/emergency-broadcast listening hobby project on GitHub — hobbyist grade, and first-mover advantage is ours (once we build volume, we overtake it); ③ the name is slightly long (9 letters) and slightly generic, so brand distinctiveness must be made up by the product and the visuals.
- Verdict: **Yes. Recommended.**

---

## 3. Recommendation

**Recommended name: EchoWatch**

Reasons (by weight):
1. **Full-marks availability**: all three key channels — GitHub (HUIIIM) / npm / PyPI — are vacant, the only one of the three; whether an npm package or a PyPI package ships first later, no rename and no suffix will be needed.
2. **Lowest collision risk**: no active same-name software project, no same-name record in the trademark rough screen, no in-category sound/shape confusion; Earshot's PyPI/GitHub audio collision and Murmur's all-line blockage are each an order of magnitude heavier.
3. **Brand feel is adequate and on-positioning**: "the internet's echo + continuous watching" echoes the tagline "The open-source listening system your AI agent can call" directly; `Watch` is a consensus root in the listening category (the Brandwatch/Awario line), so new users need zero education cost.

Alternative note: if the Chairman prefers Earshot's brand texture, it is usable at the GitHub-repository-name level, but two costs must be accepted — the Python package name would need a variant (a suffix like `earshot-py`), and it would compete long-term with `pykeio/earshot` in search results on the same stage. Not recommended as the first choice.

Follow-up suggestions (outside this round's execution scope):
1. Do a professional USPTO TESS search round before the official public release (this round was a public-web rough screen);
2. The moment the name is set, claim the spots: create the `HUIIIM/EchoWatch` repo and npm/PyPI placeholder packages (anti-squatting) — these are execution actions, awaiting the project-launch instruction;
3. Put the ECHO prefix on the quarterly trademark watch list; no action needed now.
