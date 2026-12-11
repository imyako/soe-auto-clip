from __future__ import annotations

"""Discover real songs trending on YouTube Shorts; never download copyrighted audio."""

import json
import re
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CACHE_FILE = ROOT / "review_data" / "shorts_music_chart.json"
CHART_BASE = "https://chartex.com/charts/youtube-shorts"
COUNTRIES = {
    "US": "united-states",
    "GB": "united-kingdom",
    "CA": "canada",
    "AU": "australia",
    "IN": "india",
}
CACHE_SECONDS = 6 * 60 * 60


class _ChartParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, Any]] = []
        self.row: dict[str, Any] | None = None
        self.cell: dict[str, Any] | None = None
        self.in_anchor = False
        self.anchor_depth = 0
        self.anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "tr":
            self.row = {"cells": []}
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = {"text": [], "anchors": []}
            self.row["cells"].append(self.cell)
        elif tag == "a" and self.cell is not None:
            self.in_anchor = True
            self.anchor_depth += 1
            self.anchor_text = []
            self.cell["anchors"].append({
                "href": attrs_map.get("href") or "",
                "text": "",
                "alt": attrs_map.get("aria-label") or attrs_map.get("title") or "",
            })
        elif tag == "img" and self.cell is not None and self.in_anchor:
            alt = attrs_map.get("alt") or ""
            if alt and self.cell["anchors"]:
                self.cell["anchors"][-1]["alt"] = alt

    def handle_data(self, data: str) -> None:
        if self.cell is None:
            return
        text = data.strip()
        if not text:
            return
        self.cell["text"].append(text)
        if self.in_anchor and self.cell["anchors"]:
            self.cell["anchors"][-1]["text"] += (" " if self.cell["anchors"][-1]["text"] else "") + text

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.in_anchor:
            self.in_anchor = False
        elif tag in {"td", "th"}:
            self.cell = None
        elif tag == "tr" and self.row is not None:
            cells = self.row.get("cells", [])
            if len(cells) >= 5:
                self.rows.append(self.row)
            self.row = None


def _clean(value: str) -> str:
    return re.sub(r"\\s+", " ", value).strip(" ,|")


def _cell_text(cell: dict[str, Any]) -> str:
    return _clean(" ".join(cell.get("text", [])))


def _int(value: str, default: int = 0) -> int:
    match = re.search(r"\\d+", value.replace(",", ""))
    return int(match.group()) if match else default


def _movement(value: str) -> int:
    value = value.lower()
    number = _int(value)
    if "up" in value or "↑" in value:
        return number
    if "down" in value or "↓" in value:
        return -number
    return 0


def parse_chart_html(html: str, country: str = "US", period: str = "daily") -> list[dict[str, Any]]:
    parser = _ChartParser()
    parser.feed(html)
    songs: list[dict[str, Any]] = []
    for row in parser.rows:
        cells = row["cells"]
        rank = _int(_cell_text(cells[0]))
        if rank <= 0:
            continue
        title_cell = cells[1]
        title = ""
        artists: list[str] = []
        song_url = ""
        for anchor in title_cell.get("anchors", []):
            label = _clean(anchor.get("text") or anchor.get("alt") or "")
            href = str(anchor.get("href") or "")
            if not label or "i.scdn.co" in href:
                continue
            if not title:
                title = label
                if href.startswith("https://"):
                    song_url = href
            elif label not in artists:
                artists.append(label)
        raw_title = _cell_text(title_cell)
        if not title:
            title = raw_title
        if not artists:
            artists = []
        label = _cell_text(cells[2]) if len(cells) > 2 else ""
        peak = _int(_cell_text(cells[3])) if len(cells) > 3 else rank
        previous = _int(_cell_text(cells[4]), rank) if len(cells) > 4 else rank
        change = _movement(_cell_text(cells[5])) if len(cells) > 5 else 0
        artist_text = ", ".join(artists)
        query = " ".join(x for x in (title, artist_text) if x)
        songs.append({
            "rank": rank,
            "title": title[:180],
            "artists": artist_text[:240],
            "label": label[:180],
            "peak": peak,
            "previous_rank": previous,
            "rank_change": change,
            "song_url": song_url,
            "search_url": "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query}),
            "country": country.upper(),
            "period": period,
        })
    songs.sort(key=lambda item: item["rank"])
    return songs[:50]


def fetch_chart(country: str = "US", period: str = "daily", timeout: int = 20) -> dict[str, Any]:
    country = country.upper()
    if country not in COUNTRIES:
        country = "US"
    if period not in {"daily", "weekly"}:
        period = "daily"
    url = f"{CHART_BASE}/{period}/{COUNTRIES[country]}"
    request = urllib.request.Request(url, headers={
        "User-Agent": "SOE-AutoClip/1.0 (Shorts music trend discovery)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        html = response.read().decode("utf-8", "replace")
    songs = parse_chart_html(html, country, period)
    if not songs:
        raise RuntimeError("The Shorts music chart did not return any song rows.")
    return {
        "songs": songs,
        "country": country,
        "period": period,
        "chart_url": url,
        "updated_at": time.time(),
        "source": "YouTube Shorts chart via ChartEx",
    }


def save_chart(chart: dict[str, Any], cache_file: Path | None = None) -> None:
    path = cache_file or CACHE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(chart, indent=2, ensure_ascii=False), encoding="utf-8")


def load_chart(cache_file: Path | None = None) -> dict[str, Any] | None:
    path = cache_file or CACHE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("songs"), list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return None


def get_chart(country: str = "US", period: str = "daily", force: bool = False) -> dict[str, Any]:
    cached = load_chart()
    now = time.time()
    if cached and not force and cached.get("country") == country.upper() and cached.get("period") == period:
        if now - float(cached.get("updated_at", 0)) < CACHE_SECONDS:
            return {**cached, "cached": True, "stale": False}
    try:
        chart = fetch_chart(country, period)
        save_chart(chart)
        return {**chart, "cached": False, "stale": False}
    except Exception as exc:
        if cached:
            return {
                **cached, "cached": True, "stale": True,
                "warning": f"Live chart refresh failed; showing last saved chart. {str(exc)[:180]}",
            }
        return {
            "songs": [], "country": country.upper(), "period": period,
            "chart_url": f"{CHART_BASE}/daily/{COUNTRIES.get(country.upper(), 'united-states')}",
            "updated_at": None, "cached": False, "stale": True,
            "warning": f"Could not load the live Shorts chart. {str(exc)[:180]}",
        }


def recommend_songs(
    songs: list[dict[str, Any]],
    style_tags: list[str] | None = None,
    transcript: str = "",
    limit: int = 5,
) -> list[dict[str, Any]]:
    tags = {str(tag).lower() for tag in (style_tags or [])}
    words = (transcript or "").lower()
    vibe = "high_energy" if tags & {"high_energy", "gta_style", "rage", "clutch"} else (
        "funny" if tags & {"funny", "fail"} else (
            "cinematic" if tags & {"story", "suspense"} else "general"
        )
    )
    ranked: list[dict[str, Any]] = []
    for song in songs:
        title = str(song.get("title") or "").lower()
        movement = int(song.get("rank_change") or 0)
        rank = max(1, int(song.get("rank") or 50))
        score = max(0.0, 100.0 - (rank - 1) * 1.35) + max(-5, min(12, movement)) * 1.5
        why = [f"#{rank} on the {song.get('period', 'daily')} Shorts chart"]
        genre_terms = {
            "high_energy": ("phonk", "trap", "funk", "montagem", "hardtekk", "sped up", "slowed", "remix", "bass"),
            "funny": ("funk", "pop", "dance", "sped up", "remix", "meme"),
            "cinematic": ("cinematic", "slowed", "instrumental", "ambient", "piano"),
        }
        terms = genre_terms.get(vibe, ())
        matching = [term for term in terms if term in title]
        if matching:
            score += 8
            why.append(f"style cue: {matching[0]}")
        if movement > 0:
            why.append(f"rising {movement} places")
        elif movement < 0:
            why.append(f"down {abs(movement)} places")
        if "gta" in words and any(term in title for term in ("phonk", "funk", "trap", "montagem")):
            score += 3
        ranked.append({**song, "match_score": round(score, 1), "match_reason": " · ".join(why)})
    ranked.sort(key=lambda item: (item["match_score"], -int(item.get("rank") or 99)), reverse=True)
    return ranked[:max(1, min(20, limit))]


if __name__ == "__main__":
    chart = get_chart(force=True)
    print(json.dumps(chart, indent=2, ensure_ascii=False))
