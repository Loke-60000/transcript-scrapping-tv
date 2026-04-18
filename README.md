# Scraper

Scrapes transcripts and a strict dataset mode for fully speaker-labelled scripts.

## Install

```bash
pip install -r requirements.txt
playwright install chromium
```

Optional:

```bash
pip install -e .
```

## Default output

```text
output/
  session/session.json
  state/scrape_state.json
  transcripts/
```

## Main usage

Search for a show first:

```bash
python forever_dreaming_scraper.py --search "Friends"
```

Download one show:

```bash
python forever_dreaming_scraper.py --show "Friends"
```

Download one show politely:

```bash
python forever_dreaming_scraper.py --show "Friends" --be-nice
```

Download from a list:

```bash
python forever_dreaming_scraper.py --shows-file shows.txt --be-nice
```

Package entrypoints:

```bash
forever-dreaming --search "Friends"
forever-dreaming --show "Friends" --be-nice
forever-dreaming-session
```

## What `--be-nice` does

`--be-nice` slows the scraper down so it does not hammer the site.

By default it adds a **1.5 second wait between every HTTP request**.

Use it like this:

```bash
python forever_dreaming_scraper.py --show "Friends" --be-nice
```

If you want a custom delay instead:

```bash
python forever_dreaming_scraper.py --show "Friends" --request-interval 2.0
```

## Dataset mode

```bash
python forever_dreaming_scraper.py --show "Friends" --be-nice --format-speakers
```

This mode is strict:
- it saves only episodes where dialogue is fully labelled like `Name: line`
- mixed scripts are skipped
- unlabeled scripts are skipped

## Useful flags

```bash
python forever_dreaming_scraper.py --force-refresh-session
python forever_dreaming_scraper.py --limit-shows 1 --limit-episodes-per-show 2
```