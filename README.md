# Content factory

Automated illustrated YouTube channels: Inner Shadow Files, Smart Biz TV, JOMIMI.
(BookingGecko has its own bot: vorall-factory/BookingGecko-Engine.)
Runs daily on GitHub Actions (free): replies to comments on every channel, and every day
(5 AM New York, 7 days a week) writes (Gemini), voices (Kokoro), illustrates (code-drawn mascot + Pixabay stickers),
renders and schedules one video with a framed thumbnail. Settings: `config.yaml`.

Secrets: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, DRIVE_REFRESH_TOKEN, GEMINI_API_KEY,
PIXABAY_API_KEY, and one YouTube token per channel (YT_INNER_SHADOW_REFRESH_TOKEN,
YT_SMART_BIZ_REFRESH_TOKEN). A channel without its token is skipped.

Optional: put mp3 files in a `music` folder inside a channel's Drive library for quiet background music.
