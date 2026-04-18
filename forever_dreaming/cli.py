"""CLI entrypoints for Forever Dreaming tools."""

from __future__ import annotations

import argparse

from .scraper import ForeverDreamingScraper
from .session import BrowserSessionManager


def build_scraper_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search and download Forever Dreaming transcripts")
    parser.add_argument("--session-file", default="output/session/session.json")
    parser.add_argument("--output-dir", default="output/transcripts")
    parser.add_argument("--state-file", default="output/state/scrape_state.json")
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--limit-shows", type=int, default=None)
    parser.add_argument("--limit-episodes-per-show", type=int, default=None)
    parser.add_argument("--search", default=None, help="Search show names and exit without downloading.")
    parser.add_argument(
        "--be-nice",
        action="store_true",
        help="Enable polite throttling between HTTP requests.",
    )
    parser.add_argument(
        "--request-interval",
        type=float,
        default=None,
        help="Seconds to wait between HTTP requests.",
    )
    parser.add_argument(
        "--force-refresh-session",
        action="store_true",
        help="Force a fresh browser session before searching or downloading.",
    )
    parser.add_argument(
        "--format-speakers",
        action="store_true",
        help="Try to normalize dialogue lines into 'Character: text' format before saving.",
    )
    parser.add_argument(
        "--show",
        action="append",
        dest="shows",
        default=None,
        help="Show name to scrape. Repeat flag for multiple shows.",
    )
    parser.add_argument(
        "--shows-file",
        default=None,
        help="Path to .txt or .json file containing show names to scrape.",
    )
    return parser


def scraper_main() -> None:
    parser = build_scraper_parser()
    args = parser.parse_args()
    request_interval = args.request_interval
    if args.be_nice and request_interval is None:
        request_interval = 1.5
    if request_interval is None:
        request_interval = 0.0

    scraper = ForeverDreamingScraper(
        session_file=args.session_file,
        output_dir=args.output_dir,
        state_file=args.state_file,
        delay=args.delay,
        request_interval=request_interval,
        force_refresh_session=args.force_refresh_session,
        format_speakers=args.format_speakers,
    )
    scraper.install_signal_handler()

    if args.search:
        matches = scraper.search_shows(args.search)
        if not matches:
            print(f"No shows found matching: {args.search}")
            return

        print(f"Found {len(matches)} show(s) matching: {args.search}")
        for show in matches:
            print(f"- {show['name']} | {show['url']}")
        return

    requested_show_names = scraper.load_requested_show_names(
        show_names=args.shows,
        shows_file=args.shows_file,
    )
    scraper.scrape(
        limit_shows=args.limit_shows,
        limit_episodes_per_show=args.limit_episodes_per_show,
        requested_show_names=requested_show_names,
    )


def session_main() -> None:
    parser = argparse.ArgumentParser(description="Refresh Forever Dreaming browser session")
    parser.add_argument("--session-file", default="output/session/session.json")
    args = parser.parse_args()
    BrowserSessionManager(args.session_file).refresh()
