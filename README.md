# 🎯 Youtube Niche Spy

A Python-powered research bot that uses the **YouTube Data API v3** to find long-form videos published in the last 30 days with at least 10,000 views — then automatically identifies likely **faceless channels** using keyword heuristics and exports everything to a clean CSV file.

Perfect for content creators, niche researchers, and YouTubers looking to discover trending faceless channel ideas.

---

## 📌 What It Does

- 🔍 Searches YouTube for **long-form videos (20+ minutes)**
- 📅 Filters videos published in the **last 30 days**
- 👀 Only includes videos with **10,000+ views**
- 🏷️ Extracts **unique channels** from those videos
- 🤖 Applies a **heuristic to identify likely faceless channels** (documentary, explainer, animated content)
- 📊 Exports everything to a **CSV file** you can open in Google Sheets or Excel

---

## 📁 Output Fields

| Field | Description |
|---|---|
| Channel Name | The YouTube channel name |
| Channel URL | Direct link to the channel |
| Subscribers | Total subscriber count |
| Video Title | Title of the qualifying video |
| Views | Total view count |
| Duration | Video length (e.g. 1h 20m 05s) |
| Published Date | Date the video was published |
| Likely Faceless | Yes or No |
| Faceless Reason | Why it was flagged as faceless |
| Video URL | Direct link to the video |

---

## ⚙️ Requirements

- Python 3.11+
- Google API Python Client

Install the dependency:
```bash
pip install google-api-python-client
```

---

## 🔑 Getting Your YouTube API Key

1. Go to [console.cloud.google.com](https://console.cloud.google.com/)
2. Create a new project
3. Navigate to **APIs & Services → Library**
4. Search for **YouTube Data API v3** and click **Enable**
5. Go to **APIs & Services → Credentials → + Create Credentials → API Key**
6. Copy your API key

---

## 🚀 How to Run (Windows PowerShell)

**Set your API key:**
```powershell
$env:YOUTUBE_API_KEY="YOUR_API_KEY_HERE"
```

**Run the bot:**
```powershell
python youtube_research_bot.py
```

**The results will be saved to:**
```
youtube_faceless_channels.csv
```

---

## 🛠️ Optional Flags

```powershell
# Get more results per query
python youtube_research_bot.py --max-results 100

# Save to a custom file name
python youtube_research_bot.py --output my_results.csv

# Change the minimum view threshold
python youtube_research_bot.py --min-views 50000
```

---

## 📊 Quota Usage

YouTube Data API v3 gives **10,000 units/day for free**.

| API Call | Cost |
|---|---|
| search.list (per page) | 100 units |
| videos.list (per 50 videos) | 1 unit |
| channels.list (per 50 channels) | 1 unit |

A typical full run costs **~450–600 units**, meaning you can run the bot **15–20 times per day** within the free tier.

---

## 🤖 Faceless Channel Heuristic

The bot scores each channel and video on two signals:

**Video title keywords** — matches against terms like:
`documentary`, `explained`, `breakdown`, `iceberg`, `deep dive`, `animated`, `top 10`, `analysis`, `history`, `science` and 30+ more.

**Channel name keywords** — matches terms like:
`explained`, `facts`, `history`, `science`, `mystery`, `knowledge`, `universe` and more.

It **penalises** channels whose names look like a personal name (e.g. `John Smith`) or contain vlog/personal signals like `daily`, `vlog`, `family`, `official`.

A score of **2 or higher** → tagged as `Likely Faceless: Yes`.

---

## 🔍 Search Queries Used

The bot runs across 8 targeted search queries to maximise coverage:

- documentary explained
- history explained animated
- science explained deep dive
- untold story explained
- iceberg explained
- top 10 facts
- mystery explained analysis
- technology explained breakdown

---

## ❗ Troubleshooting

| Error | Fix |
|---|---|
| `No API key provided` | Set the `YOUTUBE_API_KEY` environment variable |
| `quotaExceeded` | Wait until midnight Pacific Time for quota to reset |
| `HttpError 403` | Remove API key restrictions in Google Cloud Console |
| `ModuleNotFoundError` | Run `pip install google-api-python-client` |

---

## 📄 License

MIT License — free to use, modify and distribute.

---

## 🙌 Contributing

Pull requests are welcome! If you have ideas for improving the faceless detection heuristic or adding new features, feel free to open an issue or submit a PR.

---

*Built with ❤️ using Python and the YouTube Data API v3*
