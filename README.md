<p align="center">
  <img src="docs/logo.png" width="380" alt="Cyber Universal Downloader logo">
</p>

<h1 align="center">Cyber Universal Downloader (CUD)</h1>

<p align="center">
  One tidy place on Linux to download files, videos, music, torrents and whole websites.<br>
  A modern GTK 4 window for everyday use, and a `cud` command for the terminal.
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-1.0.0-1fa2ff">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-7cf34a">
  <img alt="platform" src="https://img.shields.io/badge/platform-Linux-lightgrey">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-blue">
</p>

---

## Why CUD?

Downloading things on Linux usually means juggling several tools: one for videos, another for files, a third
for copying websites, each with its own flags. CUD puts them behind one simple screen. You paste a link, it works out
what the link is, picks the right engine, and shows everything in one queue with live progress.

It does not try to reinvent site extraction. It stands on well-maintained projects and adds the part that
is usually missing: a friendly interface, a reliable queue, and sensible defaults.

| You want to download | CUD uses |
|---|---|
| Video or audio (YouTube, Vimeo, Reddit, X, TikTok, Instagram, Facebook, Twitch, SoundCloud and more) | [yt-dlp](https://github.com/yt-dlp/yt-dlp) |
| Direct files over HTTP, HTTPS or FTP, and torrents or magnet links | [aria2](https://aria2.github.io/) (through its JSON-RPC interface) |
| A website for offline reading | [HTTrack](https://www.httrack.com/) plus CUD's own built-in crawler and optional JavaScript rendering |
| A page archive (HTML, PDF, screenshot, WARC) *(optional)* | [ArchiveBox](https://archivebox.io/) |
| Image galleries (Imgur, Flickr, Pixiv, ArtStation and more) *(optional)* | [gallery-dl](https://github.com/mikf/gallery-dl) |

![Queue screen](docs/screenshots/queue.png)

## What you get

- **Paste and go.** Paste a link (CUD even notices links on your clipboard), pick a folder, press **Download**.
  The source is detected automatically, or you can choose it by its logo.
- **26 named sources** with their own logos in the source picker, plus Direct file, Torrent and Website.
- **A real queue.** Active, Paused, Completed, Failed and Canceled tabs, with pause, resume, cancel and retry.
  Progress, speed and time left update live. Failed downloads retry on their own with a growing delay,
  and the queue is still there after a restart.
- **Clean file names.** Videos are saved as `My Video.mp4`, not `My Video [a1B2c3D4e5F].mp4`. Name clashes get
  a number: `My Video (1).mp4`.
- **A recent list that stays short.** Home shows your latest three downloads with live status. Everything older is
  searchable in **Library** (filter by platform, type, status, date or folder).
- **Websites that actually download.** CUD picks the best technique for each site and falls back automatically
  (see [Website downloads](#website-downloads)).
- **Comfortable to look at.** A dark theme by default, a light theme if you prefer, keyboard navigation and
  screen-reader labels.
- **Careful by design.** No shell commands are ever built from text, file names are sanitised, destinations are
  validated, and passwords and tokens are kept out of the history and the logs.

## Install

CUD is built and tested on **Kali Linux**. It should run on any Debian or Ubuntu based system that has
Python 3.11 or newer and GTK 4.

### Option 1: the `.deb` installer (recommended)

Download the installer and check that it arrived intact, in one command:

```bash
curl -fLO https://github.com/cyberacademytz/cyber-universal-downloader/raw/main/cud_installer.deb \
  && echo "01ee3abc649e8f234e08e674991f25a7ebf520f1ba03259752342914160d2ea2  cud_installer.deb" | sha256sum -c -
```

You should see `cud_installer.deb: OK`. Then install it:

```bash
sudo apt install ./cud_installer.deb
```

- **SHA-256:** `01ee3abc649e8f234e08e674991f25a7ebf520f1ba03259752342914160d2ea2`
- apt also installs what CUD needs: GTK 4 for Python and `aria2`, and (as recommended packages)
  `yt-dlp` and `httrack`.
- A harmless notice such as *"Download is performed unsandboxed as root"* only means apt could not read the
  file from inside your home folder. To avoid it, copy the file to `/tmp` first.
- Open it from your application menu (search for **Cyber Universal Downloader**) or run `cud gui`.
- To remove it: `sudo apt remove cud`. Your downloads are never touched.

### Option 2: from source

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 aria2 httrack yt-dlp python3-venv
git clone https://github.com/cyberacademytz/cyber-universal-downloader.git
cd cyber-universal-downloader
python3 -m venv --system-site-packages .venv && . .venv/bin/activate
pip install -e .
cud gui
```

`--system-site-packages` lets the virtual environment use the system's GTK bindings, so nothing has to be compiled.

### Build the installer yourself

```bash
./packaging/build_deb.sh       # writes dist/cud_installer.deb and its .sha256 file
```

The build is reproducible: the same sources always give the same checksum.

### Extras

```bash
sudo apt install gallery-dl python3-keyring    # image galleries; store the proxy password in your keyring
```

Run `cud engines` at any time to see which engines are installed.

## Using the app

1. **Paste** a link into the big bar (or press *Use this link* when CUD spots one on your clipboard).
2. **Choose the source**, or leave it on the first icon (**Auto**) and let CUD decide.
3. **Pick a folder** and, if you like, adjust the options. Only the options that make sense for the link appear:
   quality and format for video, connections for files, depth and limits for websites.
4. Press **Download**. It moves to the queue straight away.

Handy to know:

- **Queue → Clear finished** and **Home → Clear** tidy up the lists. **Library → Clear history…** removes records.
  Your downloaded files are never deleted by these buttons.
- The folder button on a finished download opens the folder it was saved in and highlights the file.
- Closing the window pauses running downloads and puts them back in the queue, so they continue next time.

## Command line

Everything the window does is available from the terminal:

```bash
cud "https://example.com/file.zip"                              # a direct file
cud --platform youtube --dest ~/Videos "VIDEO_URL"              # a video
cud --audio-only --dest ~/Music "VIDEO_URL"                     # just the audio, as MP3
cud --quality 720 --subtitles "VIDEO_URL"                       # 720p with subtitles
cud --website --mode mirror --max-depth 2 "https://example.com" # an offline copy of a site
cud --website --technique browser "https://app.example.com"     # a JavaScript-driven site

cud queue list                    # see what is going on
cud queue pause 3                 # pause, resume, cancel, retry or remove by id
cud queue clear --status failed   # delete finished records (files are kept)
cud engines                       # which engines are installed
cud daemon                        # run the queue without the window
cud --no-wait "URL"               # add to the queue and return immediately
```

Press **Ctrl+C** during a foreground download to pause it; partial data is kept. Run `cud --help` for every option.

## Website downloads

Websites are the hardest thing to copy, so CUD uses an adaptive engine instead of a single tool:

| Technique | Good for |
|---|---|
| **HTTrack** | Classic, mostly static sites. Tried first when installed. |
| **Built-in crawler** | Redirects, cookies, compressed pages, lazy-loaded images, CSS `url()` and `@import`, sitemaps, awkward URLs, and resuming an interrupted copy. |
| **JavaScript rendering** | Single-page apps (React, Vue, Angular, Next.js and similar). Needs Chromium, Chrome, Brave or Edge. |

How it behaves:

- It checks the site first, then chooses a plan. If a technique returns nothing, stalls, or finds only one page
  on a many-page site, the next one takes over and CUD keeps the best result.
- Every link, image, stylesheet, font and `srcset` is rewritten so the copy opens correctly offline from `index.html`.
  Rendered pages are saved as static snapshots (scripts removed) so they look the same offline.
- You control depth, number of pages and disk usage. You can also pick a technique yourself.
- **robots.txt is always respected.** If a site needs a login, sits behind a paywall, or blocks automated clients,
  CUD tells you plainly instead of working around it.

## Where things are stored

Everything lives in `~/.local/share/cud/`:

| File | What it is |
|---|---|
| `cud.sqlite3` | Your queue, history and settings |
| `cud.log` | What the engines did (credentials removed) |
| `gui.log` | Start-up messages and errors from the window |
| `work/` | Temporary files of unfinished downloads |

## Troubleshooting

**The window does not open.** Run it attached so errors appear in the terminal, then look at the log:

```bash
cud gui --foreground
tail -30 ~/.local/share/cud/gui.log
```

**"yt-dlp is not installed" (or aria2, HTTrack).** Install it with `sudo apt install yt-dlp`, or use
`pipx install yt-dlp` for the newest version. Check with `cud engines`.

**A website stays at 0 pages.** Some servers are slow, or reject certain download tools. CUD stops a stalled
tool and tries the next technique. For details:

```bash
grep -E "crawl|fetch failed|robots" ~/.local/share/cud/cud.log | tail -20
```

**A video will not download.** Update yt-dlp (sites change often) and check that the video is public.
CUD does not handle logins or cookies.

**The list looks out of date.** Close and reopen CUD once; it refreshes on its own every second while it is open.

## Responsible use

Use CUD to download content you own, content you are explicitly allowed to download, public or openly licensed
material, or material the source website's terms permit. Respect copyright, privacy, rate limits and `robots.txt`.
CUD honours `robots.txt` for website downloads and has no features to bypass logins, authentication, paywalls, DRM
or other access restrictions. You are responsible for how you use what you download.

## For developers

```bash
python3 -m unittest discover -s tests -t .     # or: pytest
```

The tests cover URL routing, the queue, file-name safety, settings, the database, the command line, the engine
adapters (including a fake aria2 server) and the website crawler against a local test site.
The window itself is not covered by automated tests.

```
src/cud/
  core/      models, router, queue manager, database, settings, paths, security
  engines/   yt-dlp, aria2, HTTrack, ArchiveBox, gallery-dl, website engine, built-in crawler
  gui/       GTK 4 pages, styling and bundled assets
  cli.py     the cud command
packaging/   build_deb.sh (reproducible .deb)        flatpak/   manifest (needs real checksums)
docs/        architecture.md, schema.sql            tools/     asset and header helpers
```

- See [docs/architecture.md](docs/architecture.md) for how the pieces fit together and
  [docs/schema.sql](docs/schema.sql) for the database.
- To support a new site, add its domain in `core/router.py`. To add an engine, subclass `engines.base.Engine`
  and register it in `engines/__init__.py`.
- Platform badges in the source picker are simple stand-in marks in each service's brand colour
  (`tools/make_platform_icons.py`). To use an official logo, drop `<id>.svg` or `<id>.png` into
  `src/cud/gui/assets/platforms/`.

## Known limitations

- aria2 has no true sequential torrent mode; "sequential" only prefers the start and end of files.
- Website copies of very dynamic pages show a snapshot; features that need a live server (search boxes, logins,
  forms) will not work offline.
- JavaScript rendering is a static snapshot taken after the page settles; content that appears only after scrolling
  or clicking may be missing.
- The Flatpak manifest in `flatpak/` still has placeholder checksums.

## Author and licence

Created by **[www.tca.ac.tz](https://www.tca.ac.tz)**.
Released under the **MIT licence**, see [LICENSE](LICENSE).

CUD relies on the excellent work of the yt-dlp, aria2, HTTrack, ArchiveBox and gallery-dl projects.
Product names and logos shown in the app belong to their owners and are used only to identify the source site.
