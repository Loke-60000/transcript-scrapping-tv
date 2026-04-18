"""Core scraping logic for Forever Dreaming."""

from __future__ import annotations

import json
import os
import re
import signal
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .formatting import SpeakerFormatter
from .progress import tqdm
from .session import BrowserSessionManager


BASE_URL = "https://transcripts.foreverdreaming.org/"
TV_SHOWS_URL = urljoin(BASE_URL, "viewforum.php?f=1662")


class ForeverDreamingScraper:
    def __init__(
        self,
        session_file: str | Path = "output/session/session.json",
        output_dir: str | Path = "output/transcripts",
        state_file: str | Path = "output/state/scrape_state.json",
        delay: float = 0.0,
        request_interval: float = 0.0,
        force_refresh_session: bool = False,
        format_speakers: bool = False,
    ) -> None:
        self.session_file = Path(session_file)
        self.output_dir = Path(output_dir)
        self.state_file = Path(state_file)
        self.delay = delay
        self.request_interval = max(0.0, request_interval)
        self.force_refresh_session = force_refresh_session
        self.format_speakers = format_speakers
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.interrupted = False
        self.last_request_at = 0.0
        self.session_manager = BrowserSessionManager(self.session_file)
        self.speaker_formatter = SpeakerFormatter()
        self.session = self.session_manager.ensure_valid(force_refresh=self.force_refresh_session)
        self.state = self._load_state()
        if not self.state_file.exists():
            self.save_state()

    def install_signal_handler(self) -> None:
        signal.signal(signal.SIGINT, self._handle_sigint)

    def _handle_sigint(self, signum: int, frame: Any) -> None:
        self.interrupted = True
        raise KeyboardInterrupt

    def log(self, message: str) -> None:
        print(message, file=sys.stderr)

    def _load_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return {"current_episode": None, "completed_shows": {}}

        state = json.loads(self.state_file.read_text(encoding="utf-8"))
        state.setdefault("current_episode", None)
        state.setdefault("completed_shows", {})
        return state

    def save_state(self) -> None:
        self._atomic_write_json(self.state_file, self.state)

    def wait_between_requests(self) -> None:
        if self.request_interval <= 0:
            return
        elapsed = time.monotonic() - self.last_request_at
        remaining = self.request_interval - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def request_soup(self, url: str) -> BeautifulSoup:
        try:
            self.wait_between_requests()
            response = self.session.get(url, timeout=30)
            self.last_request_at = time.monotonic()
            response.raise_for_status()
            return BeautifulSoup(response.text, "lxml")
        except Exception:
            if self.interrupted:
                raise KeyboardInterrupt
            raise

    def normalize_url(self, url: str) -> str:
        return urljoin(BASE_URL, url)

    def normalize_show_name(self, value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().casefold()

    def slugify(self, value: str) -> str:
        cleaned = re.sub(r"[^\w\-() ]+", "_", value, flags=re.UNICODE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned.replace(" ", "_") or "untitled"

    def _atomic_write_text(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(content, encoding="utf-8")
        os.replace(temp_path, path)

    def _atomic_write_json(self, path: Path, payload: Any) -> None:
        self._atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))

    def extract_shows(self) -> list[dict[str, str]]:
        soup = self.request_soup(TV_SHOWS_URL)
        shows = []
        seen_urls = set()

        for anchor in soup.select("a.forumtitle"):
            name = anchor.get_text(" ", strip=True)
            href = anchor.get("href")
            if not name or not href:
                continue

            url = self.normalize_url(href)
            if url in seen_urls:
                continue

            seen_urls.add(url)
            shows.append({"name": name, "url": url})

        return shows

    def load_requested_show_names(
        self,
        show_names: list[str] | None = None,
        shows_file: str | Path | None = None,
    ) -> list[str]:
        requested = [name.strip() for name in (show_names or []) if name.strip()]
        if shows_file is None:
            return requested

        file_path = Path(shows_file)
        raw = file_path.read_text(encoding="utf-8").strip()
        if not raw:
            return requested

        if file_path.suffix.lower() == ".json":
            payload = json.loads(raw)
            if not isinstance(payload, list):
                raise ValueError(f"Expected JSON array in {file_path}")
            requested.extend(str(item).strip() for item in payload if str(item).strip())
            return requested

        requested.extend(line.strip() for line in raw.splitlines() if line.strip())
        return requested

    def filter_shows(
        self,
        shows: list[dict[str, str]],
        requested_show_names: list[str],
    ) -> list[dict[str, str]]:
        if not requested_show_names:
            return shows

        requested_lookup = {
            self.normalize_show_name(name): name for name in requested_show_names
        }
        matched = []
        matched_names = set()

        for show in shows:
            normalized = self.normalize_show_name(show["name"])
            if normalized in requested_lookup:
                matched.append(show)
                matched_names.add(normalized)

        missing = [
            original_name
            for normalized_name, original_name in requested_lookup.items()
            if normalized_name not in matched_names
        ]
        if missing:
            raise ValueError(f"Shows not found: {', '.join(missing)}")

        return matched

    def search_shows(self, query: str) -> list[dict[str, str]]:
        normalized_query = self.normalize_show_name(query)
        if not normalized_query:
            return []

        shows = self.extract_shows()
        matches = [
            show
            for show in shows
            if normalized_query in self.normalize_show_name(show["name"])
        ]
        matches.sort(key=lambda show: show["name"])
        return matches

    def extract_episodes(self, show_url: str) -> list[dict[str, str]]:
        episodes = []
        seen_urls = set()
        next_url = show_url
        visited_pages = set()

        while next_url and next_url not in visited_pages:
            visited_pages.add(next_url)
            soup = self.request_soup(next_url)

            for row in soup.select("ul.topics > li.row"):
                row_classes = set(row.get("class", []))
                if {"global-announce", "announce"} & row_classes:
                    continue

                anchor = row.select_one("a.topictitle")
                if anchor is None:
                    continue

                title = anchor.get_text(" ", strip=True)
                href = anchor.get("href")
                if not title or not href:
                    continue

                url = self.normalize_url(href)
                if url in seen_urls:
                    continue

                seen_urls.add(url)
                episodes.append({"title": title, "url": url})

            next_anchor = soup.select_one('.pagination a[rel="next"]')
            next_url = (
                self.normalize_url(next_anchor.get("href"))
                if next_anchor and next_anchor.get("href")
                else None
            )

        return episodes

    def extract_transcript(self, episode_url: str) -> dict[str, Any] | None:
        soup = self.request_soup(episode_url)
        title_node = soup.select_one("h2.topic-title a")
        content_node = soup.select_one(".post .content")
        author_node = soup.select_one(".post .author")

        if content_node is None:
            return None

        transcript_text = content_node.get_text("\n", strip=True)
        if not transcript_text:
            return None

        return {
            "title": title_node.get_text(" ", strip=True) if title_node else None,
            "url": episode_url,
            "author": author_node.get_text(" ", strip=True) if author_node else None,
            "transcript": transcript_text,
        }

    def build_episode_paths(self, show_name: str, episode_title: str) -> dict[str, Path]:
        show_slug = self.slugify(show_name)
        episode_slug = self.slugify(episode_title)
        show_dir = self.output_dir / show_slug
        return {
            "show_dir": show_dir,
            "text": show_dir / f"{episode_slug}.txt",
            "meta": show_dir / f"{episode_slug}.json",
            "show_index": show_dir / "_index.json",
        }

    def load_show_index(self, show_dir: Path) -> list[dict[str, Any]]:
        show_index = show_dir / "_index.json"
        if not show_index.exists():
            return []
        return json.loads(show_index.read_text(encoding="utf-8"))

    def save_show_index(self, show_dir: Path, items: list[dict[str, Any]]) -> None:
        self._atomic_write_json(show_dir / "_index.json", items)

    def save_global_index(self, shows: list[dict[str, Any]]) -> None:
        self._atomic_write_json(self.output_dir / "index.json", shows)

    def load_global_index(self) -> list[dict[str, Any]]:
        index_path = self.output_dir / "index.json"
        if not index_path.exists():
            return []
        return json.loads(index_path.read_text(encoding="utf-8"))

    def should_redo_episode(self, episode_url: str) -> bool:
        current = self.state.get("current_episode")
        return bool(current and current.get("episode_url") == episode_url)

    def save_episode(
        self,
        show: dict[str, str],
        episode: dict[str, str],
        transcript: dict[str, Any],
    ) -> dict[str, Any] | None:
        episode_title = transcript["title"] or episode["title"]
        paths = self.build_episode_paths(show["name"], episode_title)
        paths["show_dir"].mkdir(parents=True, exist_ok=True)

        transcript_text = transcript["transcript"]
        formatting = {"applied": False, "speaker_line_count": 0, "mode": "disabled"}
        if self.format_speakers:
            formatting = self.speaker_formatter.format(transcript_text)
            if not formatting["applied"]:
                return None
            transcript_text = formatting["text"]

        metadata = {
            "show": show["name"],
            "show_url": show["url"],
            "episode_title": episode_title,
            "episode_url": episode["url"],
            "author": transcript["author"],
            "text_file": paths["text"].name,
            "metadata_file": paths["meta"].name,
            "speaker_formatting": formatting,
        }

        self._atomic_write_text(paths["text"], transcript_text)
        self._atomic_write_json(paths["meta"], metadata)
        return metadata

    def scrape(
        self,
        limit_shows: int | None = None,
        limit_episodes_per_show: int | None = None,
        requested_show_names: list[str] | None = None,
    ) -> None:
        shows_bar = None
        episodes_bar = None
        global_index = self.load_global_index()

        try:
            shows = self.extract_shows()
            shows = self.filter_shows(shows, requested_show_names or [])
            if limit_shows is not None:
                shows = shows[:limit_shows]

            shows_bar = tqdm(shows, total=len(shows), desc="Shows", leave=True)

            for show in shows_bar:
                shows_bar.set_postfix_str(show["name"][:50])
                episodes = self.extract_episodes(show["url"])
                if limit_episodes_per_show is not None:
                    episodes = episodes[:limit_episodes_per_show]

                show_dir = self.build_episode_paths(show["name"], "placeholder")["show_dir"]
                show_index_items = self.load_show_index(show_dir)
                saved_episode_urls = {item["episode_url"] for item in show_index_items}

                episodes_bar = tqdm(
                    episodes,
                    total=len(episodes),
                    desc=f"Episodes: {show['name'][:30]}",
                    leave=False,
                )

                for episode in episodes_bar:
                    episode_title = episode["title"]
                    episodes_bar.set_postfix_str(episode_title[:50])
                    paths = self.build_episode_paths(show["name"], episode_title)
                    redo_current_episode = self.should_redo_episode(episode["url"])

                    if (
                        not redo_current_episode
                        and episode["url"] in saved_episode_urls
                        and paths["text"].exists()
                        and paths["meta"].exists()
                    ):
                        continue

                    self.state["current_episode"] = {
                        "show_name": show["name"],
                        "show_url": show["url"],
                        "episode_title": episode_title,
                        "episode_url": episode["url"],
                    }
                    self.save_state()

                    transcript = self.extract_transcript(episode["url"])
                    if transcript is None:
                        raise RuntimeError(f"No transcript content found for {episode['url']}")

                    metadata = self.save_episode(show, episode, transcript)
                    if metadata is None:
                        self.state["current_episode"] = None
                        self.save_state()
                        continue

                    show_index_items = [
                        item for item in show_index_items if item["episode_url"] != metadata["episode_url"]
                    ]
                    show_index_items.append(metadata)
                    show_index_items.sort(key=lambda item: item["episode_title"])
                    self.save_show_index(paths["show_dir"], show_index_items)
                    saved_episode_urls.add(metadata["episode_url"])

                    self.state["completed_shows"][show["url"]] = {
                        "show": show["name"],
                        "downloaded_episodes": len(show_index_items),
                        "known_episodes": len(episodes),
                    }
                    self.state["current_episode"] = None
                    self.save_state()

                    if self.delay:
                        time.sleep(self.delay)

                episodes_bar.close()
                episodes_bar = None

                show_summary = {
                    "show": show["name"],
                    "show_url": show["url"],
                    "show_slug": self.slugify(show["name"]),
                    "episode_count": len(show_index_items),
                }
                global_index = [item for item in global_index if item["show_url"] != show["url"]]
                global_index.append(show_summary)
                global_index.sort(key=lambda item: item["show"])
                self.save_global_index(global_index)
        except KeyboardInterrupt:
            self.interrupted = True
            self.save_state()
            current_episode = self.state.get("current_episode")
            if current_episode:
                self.log(
                    "Interrupted. Saved state while processing "
                    f"{current_episode['show_name']} / {current_episode['episode_title']}. "
                    "Rerun the script to restart that episode safely."
                )
            else:
                self.log("Interrupted. Saved state. Rerun the script to continue.")
        finally:
            if episodes_bar is not None:
                episodes_bar.close()
            if shows_bar is not None:
                shows_bar.close()
