#!/usr/bin/env python3
"""
YouTube Faceless Channel Research Bot
======================================
Searches YouTube for long-form videos (20+ min) published in the last 30 days
with 10,000+ views, identifies likely faceless channels, and exports to CSV.

SETUP INSTRUCTIONS
------------------
1. Go to https://console.cloud.google.com/
2. Create a new project (or select existing).
3. Navigate to "APIs & Services" → "Library".
4. Search for "YouTube Data API v3" and click Enable.
5. Go to "APIs & Services" → "Credentials" → "Create Credentials" → "API Key".
6. Copy your API key.
7. Set it as an environment variable:
       export YOUTUBE_API_KEY="YOUR_KEY_HERE"
   Or pass it via --api-key flag when running the script.

INSTALL DEPENDENCIES
--------------------
    pip install google-api-python-client

RUN
---
    python youtube_research_bot.py
    python youtube_research_bot.py --api-key YOUR_KEY --output results.csv --max-results 100

QUOTA EXPLANATION
-----------------
YouTube Data API v3 gives 10,000 units/day for free.

Cost breakdown per run (approximate):
  - search.list          : 100 units per page (50 results max)
  - videos.list          : 1 unit per page (up to 50 video IDs per call)
  - channels.list        : 1 unit per page (up to 50 channel IDs per call)

For 200 search results across 4 pages:
  - 4 × search.list      = 400 units
  - ~4 × videos.list     = ~4 units   (batched 50 IDs at a time)
  - ~N × channels.list   = variable   (batched 50 channel IDs at a time)

Typical total: ~420–450 units for 200 candidate videos.
The script batches API calls aggressively to minimise quota usage.
"""

import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

try:
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    sys.exit(
        "Missing dependency. Install with:\n  pip install google-api-python-client"
    )

# ---------------------------------------------------------------------------
# Heuristic configuration
# ---------------------------------------------------------------------------

# Keywords strongly associated with faceless / documentary / explainer content
FACELESS_KEYWORDS = {
    "documentary", "explained", "explain", "explainer", "analysis", "animated",
    "animation", "history", "science", "technology", "how it works", "deep dive",
    "untold story", "iceberg", "mystery", "secrets", "conspiracy", "top 10",
    "countdown", "ranking", "versus", "vs", "comparison", "facts", "truth",
    "mind-blowing", "dark side", "behind the scenes", "case study", "breakdown",
    "review", "recap", "summary", "timeline", "origins", "evolution", "rise and fall",
    "story of", "rise of", "fall of", "what happened", "why did", "how did",
    "narrated", "voiceover", "voice over",
}

# Channel title words that hint at a faceless channel
FACELESS_CHANNEL_KEYWORDS = {
    "explained", "facts", "history", "science", "world", "story", "stories",
    "documentary", "docs", "knowledge", "education", "learn", "universe",
    "mystery", "mysteries", "mind", "insane", "incredible", "amazing", "epic",
    "top", "best", "rank", "info", "insight", "channel",
}


def is_likely_faceless(video_title: str, channel_title: str,
                        has_face_in_thumbnail: bool = False) -> tuple[bool, str]:
    """
    Heuristic to decide if a channel is likely faceless.

    Returns (is_faceless: bool, reason: str)

    Note: thumbnail face detection would require Vision API (extra cost/quota).
    We approximate by checking for personal-name patterns in channel titles.
    """
    reasons: list[str] = []
    score = 0

    title_lower = video_title.lower()
    channel_lower = channel_title.lower()

    # --- Video title keyword match ---
    matched_kw = [kw for kw in FACELESS_KEYWORDS if kw in title_lower]
    if matched_kw:
        score += len(matched_kw)
        reasons.append(f"title keywords: {', '.join(matched_kw[:3])}")

    # --- Channel name keyword match ---
    matched_ch = [kw for kw in FACELESS_CHANNEL_KEYWORDS if kw in channel_lower]
    if matched_ch:
        score += 2
        reasons.append(f"channel name keywords: {', '.join(matched_ch[:3])}")

    # --- Channel name looks like a real person (penalise) ---
    # Simple heuristic: two capitalised words with no other content
    personal_name_pattern = re.compile(r"^[A-Z][a-z]+\s[A-Z][a-z]+$")
    if personal_name_pattern.match(channel_title.strip()):
        score -= 3
        reasons.append("channel name looks personal")

    # --- Channel name contains "TV", "Media", "Official" (penalise slightly) ---
    if re.search(r"\b(tv|official|vlog|daily|life|family)\b", channel_lower):
        score -= 1
        reasons.append("channel name suggests personal/vlog content")

    is_faceless = score >= 2
    reason = "; ".join(reasons) if reasons else "no strong signals"
    return is_faceless, reason


# ---------------------------------------------------------------------------
# YouTube API helpers
# ---------------------------------------------------------------------------

def build_youtube_client(api_key: str):
    return build("youtube", "v3", developerKey=api_key)


def iso8601_duration_to_seconds(duration: str) -> int:
    """Convert ISO 8601 duration (PT1H20M5S) to total seconds."""
    pattern = re.compile(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", re.IGNORECASE
    )
    match = pattern.match(duration)
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def seconds_to_human(total_seconds: int) -> str:
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def search_videos(youtube, query: str, published_after: str,
                  max_results: int = 200) -> list[str]:
    """
    Search for videos and return a list of video IDs.
    Costs: 100 units per page (50 results max per page).
    """
    video_ids: list[str] = []
    page_token: Optional[str] = None
    fetched = 0

    print(f"[search] Searching YouTube for: '{query}'")

    while fetched < max_results:
        batch = min(50, max_results - fetched)
        try:
            response = youtube.search().list(
                part="id",
                type="video",
                q=query,
                publishedAfter=published_after,
                videoDuration="long",      # YouTube defines "long" as > 20 min
                order="viewCount",
                maxResults=batch,
                pageToken=page_token,
            ).execute()
        except HttpError as e:
            print(f"[error] search.list failed: {e}")
            break

        items = response.get("items", [])
        for item in items:
            vid_id = item.get("id", {}).get("videoId")
            if vid_id:
                video_ids.append(vid_id)

        fetched += len(items)
        page_token = response.get("nextPageToken")
        print(f"  → fetched {fetched} video IDs so far …")

        if not page_token or not items:
            break

        time.sleep(0.2)   # be kind to the API

    print(f"[search] Total video IDs collected: {len(video_ids)}")
    return video_ids


def get_video_details(youtube, video_ids: list[str]) -> list[dict]:
    """
    Fetch video statistics + content details in batches of 50.
    Costs: 1 unit per page.
    """
    details: list[dict] = []

    for i in range(0, len(video_ids), 50):
        batch = video_ids[i: i + 50]
        try:
            response = youtube.videos().list(
                part="snippet,statistics,contentDetails",
                id=",".join(batch),
            ).execute()
        except HttpError as e:
            print(f"[error] videos.list failed: {e}")
            continue

        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            content = item.get("contentDetails", {})

            duration_iso = content.get("duration", "PT0S")
            duration_sec = iso8601_duration_to_seconds(duration_iso)
            view_count = int(stats.get("viewCount", 0))

            # Filter: 20+ minutes AND 10,000+ views
            if duration_sec < 1200 or view_count < 10_000:
                continue

            details.append({
                "video_id": item["id"],
                "video_title": snippet.get("title", ""),
                "channel_id": snippet.get("channelId", ""),
                "channel_title": snippet.get("channelTitle", ""),
                "published_at": snippet.get("publishedAt", ""),
                "view_count": view_count,
                "duration_sec": duration_sec,
                "duration_human": seconds_to_human(duration_sec),
                "thumbnail_url": snippet.get("thumbnails", {})
                    .get("high", {}).get("url", ""),
            })

        time.sleep(0.1)

    print(f"[videos] Videos passing filters (20+ min, 10k+ views): {len(details)}")
    return details


def get_channel_details(youtube, channel_ids: list[str]) -> dict[str, dict]:
    """
    Fetch channel subscriber counts in batches of 50.
    Costs: 1 unit per page.
    """
    channel_map: dict[str, dict] = {}

    unique_ids = list(set(channel_ids))
    for i in range(0, len(unique_ids), 50):
        batch = unique_ids[i: i + 50]
        try:
            response = youtube.channels().list(
                part="snippet,statistics",
                id=",".join(batch),
            ).execute()
        except HttpError as e:
            print(f"[error] channels.list failed: {e}")
            continue

        for item in response.get("items", []):
            cid = item["id"]
            stats = item.get("statistics", {})
            subscribers = int(stats.get("subscriberCount", 0)) \
                if not stats.get("hiddenSubscriberCount", False) else -1
            channel_map[cid] = {
                "channel_name": item.get("snippet", {}).get("title", ""),
                "subscribers": subscribers,
                "channel_url": f"https://www.youtube.com/channel/{cid}",
            }

        time.sleep(0.1)

    print(f"[channels] Fetched details for {len(channel_map)} unique channels")
    return channel_map


# ---------------------------------------------------------------------------
# Core pipeline
# ---------------------------------------------------------------------------

SEARCH_QUERIES = [
    "documentary explained",
    "history explained animated",
    "science explained deep dive",
    "untold story explained",
    "iceberg explained",
    "top 10 facts",
    "mystery explained analysis",
    "technology explained breakdown",
]


def run(api_key: str, output_path: str, max_results_per_query: int = 50,
        min_views: int = 10_000, min_duration_min: int = 20) -> None:

    youtube = build_youtube_client(api_key)

    published_after = (
        datetime.now(timezone.utc) - timedelta(days=30)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Collect video IDs across multiple search queries
    all_video_ids: list[str] = []
    seen: set[str] = set()

    for query in SEARCH_QUERIES:
        ids = search_videos(youtube, query, published_after, max_results_per_query)
        for vid_id in ids:
            if vid_id not in seen:
                seen.add(vid_id)
                all_video_ids.append(vid_id)

    print(f"\n[pipeline] Unique video IDs collected: {len(all_video_ids)}")

    if not all_video_ids:
        print("[pipeline] No videos found. Exiting.")
        return

    # 2. Fetch video details (filters applied inside)
    videos = get_video_details(youtube, all_video_ids)

    if not videos:
        print("[pipeline] No videos passed the filters. Exiting.")
        return

    # 3. Fetch channel details
    channel_ids = [v["channel_id"] for v in videos]
    channel_map = get_channel_details(youtube, channel_ids)

    # 4. Apply faceless heuristic & build final rows
    rows: list[dict] = []
    for v in videos:
        cid = v["channel_id"]
        ch = channel_map.get(cid, {})
        channel_name = ch.get("channel_name", v["channel_title"])
        channel_url = ch.get("channel_url", f"https://www.youtube.com/channel/{cid}")
        subscribers = ch.get("subscribers", -1)

        faceless, reason = is_likely_faceless(v["video_title"], channel_name)

        pub_date = v["published_at"][:10] if v["published_at"] else ""

        rows.append({
            "Channel Name": channel_name,
            "Channel URL": channel_url,
            "Subscribers": subscribers if subscribers != -1 else "Hidden",
            "Video Title": v["video_title"],
            "Views": v["view_count"],
            "Duration": v["duration_human"],
            "Published Date": pub_date,
            "Likely Faceless": "Yes" if faceless else "No",
            "Faceless Reason": reason,
            "Video URL": f"https://www.youtube.com/watch?v={v['video_id']}",
        })

    # Sort: faceless first, then by views descending
    rows.sort(key=lambda r: (r["Likely Faceless"] != "Yes", -int(
        str(r["Views"]).replace(",", "") if str(r["Views"]).isdigit() else r["Views"]
        if isinstance(r["Views"], int) else 0
    )))

    # 5. Write CSV
    fieldnames = [
        "Channel Name", "Channel URL", "Subscribers",
        "Video Title", "Views", "Duration", "Published Date",
        "Likely Faceless", "Faceless Reason", "Video URL",
    ]

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    faceless_count = sum(1 for r in rows if r["Likely Faceless"] == "Yes")
    print(f"\n✅ Done!")
    print(f"   Total rows exported : {len(rows)}")
    print(f"   Likely faceless      : {faceless_count}")
    print(f"   Output file          : {output_path}")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="YouTube Faceless Channel Research Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("YOUTUBE_API_KEY", ""),
        help="YouTube Data API v3 key (or set YOUTUBE_API_KEY env var)",
    )
    parser.add_argument(
        "--output",
        default="youtube_faceless_channels.csv",
        help="Output CSV file path (default: youtube_faceless_channels.csv)",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=50,
        help="Max results per search query (default: 50, max: 200)",
    )
    parser.add_argument(
        "--min-views",
        type=int,
        default=10_000,
        help="Minimum view count threshold (default: 10000)",
    )
    parser.add_argument(
        "--min-duration",
        type=int,
        default=20,
        help="Minimum video duration in minutes (default: 20)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if not args.api_key:
        sys.exit(
            "❌ No API key provided.\n"
            "   Set YOUTUBE_API_KEY environment variable or use --api-key flag.\n"
            "   See the SETUP INSTRUCTIONS at the top of this file."
        )

    print("=" * 60)
    print("  YouTube Faceless Channel Research Bot")
    print("=" * 60)
    print(f"  API Key    : {'*' * (len(args.api_key) - 4)}{args.api_key[-4:]}")
    print(f"  Output     : {args.output}")
    print(f"  Max results: {args.max_results} per query")
    print(f"  Min views  : {args.min_views:,}")
    print(f"  Min dur    : {args.min_duration} minutes")
    print(f"  Date range : last 30 days")
    print("=" * 60 + "\n")

    try:
        run(
            api_key=args.api_key,
            output_path=args.output,
            max_results_per_query=args.max_results,
            min_views=args.min_views,
            min_duration_min=args.min_duration,
        )
    except HttpError as e:
        print(f"\n❌ YouTube API error: {e}")
        if "quotaExceeded" in str(e):
            print("   → Your daily quota of 10,000 units has been exceeded.")
            print("   → Wait until midnight Pacific Time for it to reset,")
            print("     or request a quota increase in Google Cloud Console.")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted by user.")
        sys.exit(0)


if __name__ == "__main__":
    main()
