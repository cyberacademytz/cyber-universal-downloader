# Cyber Universal Downloader (CUD)

<<<<<<< HEAD
**Cyber Universal Downloader (CUD)** is a Linux desktop download manager with a
simple GUI workflow: select a source, paste a link, choose a destination, and download.

CUD is designed for lawful downloading of content the user is authorized to access,
including direct files, public/openly licensed media, torrents, and website pages
permitted for offline saving.

## Features

- GTK 4 graphical interface for Linux
- Paste a URL and start a download
- Auto-detect direct file links and supported media links
- Download queue with pause, resume, cancel, and retry
- Download history and library
- Direct HTTP/HTTPS/FTP downloads via aria2
- Supported video/audio platforms via yt-dlp
- Offline website mirroring via HTTrack
- Optional website archiving via ArchiveBox
- Command-line interface: `cud`
- SQLite-backed settings, queue, and history

## Acceptable use

Use CUD only to download content you own, content explicitly authorized for
download, public/openly licensed material, or material permitted by the source
website’s terms.

Respect copyright, privacy, website terms of service, rate limits, and robots.txt.
CUD does not include features to bypass authentication, DRM, paywalls, or access
restrictions.

## Installation

Documentation and installation instructions will be added as development progresses.

## License

MIT License
=======
A universal download manager for Linux with a GTK 4 interface and a `cud` command line.
It wraps well-maintained engines instead of re-implementing site extraction:

| Need | Engine |
|---|---|
| Video / audio platforms (YouTube, Vimeo, Reddit, X, TikTok, Instagram, Facebook, …) | [yt-dlp](https://github.com/yt-dlp/yt-dlp) |
| Direct HTTP/HTTPS/FTP files and torrents/magnets | [aria2](https://aria2.github.io/) via JSON-RPC |
| Offline website mirror | [HTTrack](https://www.httrack.com/) |
| Website archive snapshot (optional) | [ArchiveBox](https://archivebox.io/) |
| Image galleries (optional) | [gallery-dl](https://github.com/mikf/gallery-dl) |

> **Responsible use.** Respect copyright, website terms, privacy and robots.txt. CUD honours robots.txt for website
> downloads and has no features to bypass logins, paywalls, DRM or rate limits.

<p align="center"><img src="docs/logo.png" width="420" alt="CUD logo"></p>

![Screenshot: New download](docs/screenshots/home.png) <!-- placeholder -->
![Screenshot: Queue](docs/screenshots/queue.png) <!-- placeholder -->
![Screenshot: Library](docs/screenshots/library.png) <!-- placeholder -->

## Features

* Paste a link → auto-detect (or choose the source) → pick folder/options → **Download**.
* Clipboard URL detection, options that adapt to the link type, estimated size where possible.
* Queue with Active / Paused / Completed / Failed / Canceled tabs, pause, resume, cancel, retry,
  automatic retries with backoff, state persisted in SQLite and restored after restart.
* Library with search and filters (platform, type, status, date, folder), re-download, delete record.
* Settings: default folder/quality, concurrency, speed limit, proxy (password in keyring), theme, engine checks.
* First-launch acceptable-use screen.
* Safe by design: argument-list subprocesses only, sanitized filenames, validated destinations,
  unique temp dirs, credentials stripped from stored URLs and redacted from logs.

## Install

### Easiest: the .deb installer (Debian, Ubuntu, Kali, Mint, ...)
```bash
./packaging/build_deb.sh                 # creates dist/cud_installer.deb  (or use the prebuilt file)
sudo apt install ./cud_installer.deb     # installs CUD + its dependencies (GTK 4, aria2, yt-dlp, httrack)
```
Then either run `cud gui` or open **Cyber Universal Downloader** from your application menu.
`cud gui` starts the window in the background and returns your terminal immediately
(use `cud gui --foreground` to see errors live; they are also written to
`~/.local/share/cud/gui.log`). Remove it with `sudo apt remove cud`.

### From source
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 aria2 httrack yt-dlp python3-venv
python3 -m venv --system-site-packages .venv && . .venv/bin/activate
pip install -e .
cud gui
```

### Flatpak
```bash
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.cud.CyberUniversalDownloader.yml
```
The manifest contains placeholder checksums/versions that must be filled in first (see comments in the file).

## Website downloads (offline copies)

The **Website** source uses an adaptive engine that picks the best technique for each site and falls back
automatically when one does not work:

| Technique | Best for |
|---|---|
| HTTrack | classic static sites (used first when installed) |
| Built-in crawler | redirects, cookies, gzip, `srcset`/lazy-loaded images, CSS `url()`/`@import`, sitemaps, odd URLs, resume |
| JavaScript rendering | single-page apps (React, Vue, Angular, Next.js…) - needs Chromium, Chrome, Brave or Edge |

* Sites that are clearly JavaScript-driven go straight to rendering; if a technique returns nothing (or one
  page for a many-page site) the next one is tried and the best result is kept. Choose a technique manually
  in the options (`--technique auto|httrack|builtin|browser` on the CLI).
* Every link, image, stylesheet, font and `srcset` is rewritten so the copy works offline from `index.html`.
  Rendered pages are saved as static snapshots (scripts removed) so they look the same offline.
* Limits for depth, pages and disk usage apply to all techniques; interrupted copies resume.
* robots.txt is always honoured. Content behind a login or paywall, or sites that block automated clients,
  are reported with a clear message - CUD does not work around them.

## Usage

GUI: `cud gui` (or launch it from your application menu).

CLI:
```bash
cud "https://example.com/file.zip"
cud --platform youtube --dest ~/Downloads/Videos "URL"
cud --audio-only --dest ~/Downloads/Music "URL"
cud --website --mode mirror --max-depth 2 --dest ~/Downloads/Sites "URL"
cud --website --technique browser "URL"   # render JavaScript sites
cud queue list
cud queue pause <id>
cud queue resume <id>
cud queue cancel <id>
cud queue retry <id>
cud queue clear [--status completed|failed|canceled|all]   # delete finished records (files are kept)
cud engines            # which engines are installed
cud daemon             # run the queue worker without the GUI
cud --no-wait URL      # only enqueue; the GUI or `cud daemon` downloads it
```
Ctrl+C during a foreground `cud` download pauses it and keeps partial data.

## Development

```bash
python3 -m unittest discover -s tests -t .     # or: pytest
```
Tests cover URL routing, queue management, filename sanitization, settings, database behaviour, CLI parsing
and engine adapters (command construction, parsers, a fake aria2 RPC server). GUI code is not covered by
automated tests.

Layout: see [docs/architecture.md](docs/architecture.md); database schema: [docs/schema.sql](docs/schema.sql).

## Known limitations

* aria2 has no true sequential torrent mode; "sequential" prefers file head/tail pieces and in-order streaming.
* Pausing restarts the engine process on resume (yt-dlp/aria2 continue from partial files).
* HTTrack progress is approximate (based on output lines and bytes on disk against your limits).
* Without `python3-keyring` the proxy password is kept for the current session only.
* Instagram, Facebook, etc. content that requires login cannot be downloaded: CUD offers no cookie or login handling.

## Author & licence

Author: **[www.tca.ac.tz](https://www.tca.ac.tz)**.
Released under the **MIT licence** (see [LICENSE](LICENSE)); every source file carries an author/licence header
(`tools/add_headers.py` keeps them consistent).

Platform badges in the source picker are simple stand-in marks in each service's brand colour, generated by
`tools/make_platform_icons.py`. Product names and colours belong to their owners and are used only to identify the
source site. To use an official logo instead, drop `<id>.svg` or `<id>.png` into `src/cud/gui/assets/platforms/`.
>>>>>>> 3c84fbc (Initial commit)
