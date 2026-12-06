# Architecture

```mermaid
flowchart TD
    subgraph UI["Front ends"]
        GUI["GTK 4 GUI<br/>gui/*"]
        CLI["cud CLI<br/>cli.py"]
    end
    subgraph Core["core/"]
        ROUTER["router.py<br/>validate + detect + route"]
        QM["queue_manager.py<br/>scheduler + worker threads"]
        DB[("SQLite<br/>downloads · resume_metadata · settings")]
        SET["settings.py<br/>validation, keyring"]
        PATHS["paths.py / security.py<br/>sanitize, safe dirs, redaction"]
    end
    subgraph Engines["engines/ (adapters)"]
        YT["yt-dlp"]
        AR["aria2 (JSON-RPC)"]
        HT["HTTrack"]
        AB["ArchiveBox (opt.)"]
        GD["gallery-dl (opt.)"]
    end
    GUI -->|"add / pause / resume / cancel"| QM
    CLI --> QM
    GUI --> ROUTER
    QM --> ROUTER
    QM <--> DB
    QM --> SET
    QM -->|"EngineContext"| YT & AR & HT & AB & GD
    YT & AR & HT & AB & GD -->|"Progress callbacks"| QM
    QM -->|"events (worker thread)"| GUI
    GUI -->|"GLib.idle_add"| GUI
```

## Flow of one download

1. The GUI/CLI validates the URL and destination, then asks `router.route()` which engine fits.
   Unknown URLs are probed with a HEAD request (off the UI thread); if still unclear the user chooses.
2. `QueueManager.add()` stores a `queued` row in SQLite (credentials stripped from the URL).
3. The scheduler thread claims queued rows atomically (`UPDATE … WHERE status='queued'`) up to
   *max simultaneous downloads* and starts one worker thread per job.
4. The worker gives the engine a unique temp directory (`work/job-<id>`) and an `EngineContext`
   (options, settings, `JobControl` for pause/cancel, a `report()` callback).
5. The engine runs `yt-dlp`/`HTTrack`/… via `subprocess` with an argument list (never a shell), or talks
   to a private `aria2c --enable-rpc` bound to 127.0.0.1 with a random secret.
6. Progress is throttled (≈2×/s), written to SQLite and broadcast to listeners. The GUI re-dispatches
   events with `GLib.idle_add`, so widgets are only touched on the GTK main thread.
7. On success finished files are moved to the destination with the collision policy
   (rename `name (1).ext` / overwrite / skip). On pause the temp dir is kept, so the engine
   resumes (`.part`, `.aria2` control files). On cancel it is deleted.

## Threading model

| Thread | Work |
|---|---|
| GTK main thread | widgets only |
| `cud-scheduler` | applies cross-process commands, claims jobs |
| `cud-job-<id>` | engine run, retries with backoff, finalization |
| short-lived threads | URL probing, size estimates, update checks (`run_in_thread`) |

## Multi-process behaviour

GUI, `cud daemon` and the `cud` CLI share one SQLite file (WAL mode). `owner_pid` records who runs a
job; `pending_command` carries pause/cancel requests to the owner. On start-up, `running` rows whose
owner process is dead go back to `queued`.

## Adding a platform or engine

* New site for an existing engine: add its domain to `_PLATFORM_HOSTS` in `core/router.py`.
* New engine: subclass `engines.base.Engine` (`executable()`, `run(ctx)`), add an `EngineId`, register it in
  `engines/__init__.py`, and map a platform to it in `router._PLATFORM_TO_ROUTE`.

## Website engine

`engines/website_engine.py` probes the start page (reachability, robots.txt, "is this a JavaScript shell?")
and builds a plan: HTTrack -> built-in crawler (`engines/webcrawler.py`) -> browser rendering. Each attempt
writes into its own folder; the result with the most pages wins and is moved into the job's work directory.
The crawler stores a manifest (URL -> file, links) so a paused job resumes without refetching, then rewrites
all links for offline use in a second pass.
