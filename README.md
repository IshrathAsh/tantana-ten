# Tantana Ten

Ten news cards a day, then you're done. No feed, no notifications, no accounts.

- `news_digest.py` builds `site/data.json` (top 10 per topic) from RSS feeds.
- `site/` is the PWA (installable, works offline).
- `.github/workflows/daily.yml` refreshes the news daily and deploys to GitHub Pages.

Optional: add an `ANTHROPIC_API_KEY` repo secret for proper 2-sentence summaries.
