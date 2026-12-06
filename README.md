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

<img width="1920" height="1044" alt="cud" src="https://github.com/user-attachments/assets/7e56ab24-fa12-4d8b-b0d8-86de2ecbff2b" />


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

## Author and licence

Created by **[www.tca.ac.tz](https://www.tca.ac.tz)**.
Released under the **MIT licence**, see [LICENSE](LICENSE).

CUD relies on the excellent work of the yt-dlp, aria2, HTTrack, ArchiveBox and gallery-dl projects.
Product names and logos shown in the app belong to their owners and are used only to identify the source site.
