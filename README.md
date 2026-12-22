# kobo-morning-paper: a morning newspaper for your Kobo or Xteink

Every morning a fresh EPUB of about 10 articles appears on your reader. On a Kobo you tap sync; on an Xteink X4 Classic running CrossPoint you pull it from an OPDS catalog. No cable, no app.

![System design](preview.png)

This repo is the code behind that pipeline. You run it on your own server. Nothing here calls a hosted service except the sites you read and, optionally, your own LLM.

## How it works

1. **Interest model** (`scripts/kobo-interests.py`, 5:15 AM) reads up to five sources, read-only, and writes one file: `interests.json`.
   - Reading activity 35%: Kobo progress for the last 30 days (from Calibre-Web), plus Audiobookshelf progress.
   - Media requests 30%: titles you asked your server to fetch (a JSONL log and/or Seerr/Overseerr requests).
   - Genres 20%: your standing genres from `config.json`.
   - TikTok & Instagram 10%: public TikTok collections, read with yt-dlp. The code reads TikTok collections only; Instagram has no reader in this repo.
   - Miscellaneous 5%: backed projects, at most one item. The code reads Kickstarter "You just backed" emails over IMAP.
   - If a source is not configured or fails, its weight moves to Reading activity and Media requests (35:30), and `interests.json` says why.
2. **Curation** (5:30 AM): an LLM reads `interests.json` and picks about 10 articles into `queue.txt`. This step is **yours to plug in**. See `curate.example.sh` for the contract. No curation agent ships in this repo.
3. **Fetch + extract** (`scripts/kobo-digest-build.py`, 6:00 AM): trafilatura turns each URL into clean article text.
4. **Build edition**: ebooklib writes one EPUB, newest first, one chapter per article, with a generated cover and a navigable front page. The cover size and front-page style follow `reader_profile`:
   - `kobo` (default): front page is a column of linked images sized for a Kobo.
   - `xteink_x4_classic`: 480x800 cover and a text-link front page for CrossPoint on the Xteink X4 Classic.
5. **Calibre** (optional): `calibredb add_format` replaces the EPUB on the same Calibre book in place.
6. **Kobo profile**: `scripts/kepub_ensure.py` adds a KEPUB, the build puts the book on the Calibre-Web `kobo_sync` shelf, and restarts Calibre-Web so Kobo Sync offers it. Tap sync on the Kobo.
7. **Xteink profile**: the build skips the KEPUB/shelf/restart steps and also writes `opds.xml` next to the EPUB. Fetch the edition from Calibre-Web's OPDS catalog (or the static `opds.xml`) with CrossPoint's OPDS Browser.

`scripts/kobo-queue.py` is a small intake helper. It reads a message, finds lines that look like `kobo: https://...`, and appends them to `queue.txt`. Anything that can run a command can feed it (a chat bot, an SSH shortcut).

## What you need

- A server that runs scheduled jobs (cron) and Docker (Docker is only needed for the Calibre update step)
- Calibre and Calibre-Web for the standard OPDS/Kobo delivery (or set `calibre_enabled` to false and serve `opds.xml` from any static HTTP server)
- A Kobo e-reader, or an Xteink X4 Classic running CrossPoint
- An LLM, or any tool, for the curation step
- Python 3.10 or newer

## Setup

1. **Install.**
   ```
   git clone https://github.com/jstriblet/kobo-morning-paper.git
   cd kobo-morning-paper
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
   `opencv-python-headless` and `numpy` are only for the lead-image face filter. `yt-dlp` is only for TikTok collections.

2. **Configure.** `cp config.example.json config.json`, then edit it. The keys that matter first:
   - `reader_profile`: `kobo` (default) or `xteink_x4_classic` (Xteink X4 Classic + CrossPoint). See [Xteink X4 Classic + CrossPoint](#xteink-x4-classic--crosspoint).
   - `data_dir`: where the pipeline keeps `queue.txt`, `articles/`, `interests.json` and the EPUB.
   - `paper_title`, `paper_tagline`: printed on the cover and front page.
   - `calibre_library`: the folder that holds Calibre's `metadata.db`.
   - `calibre_web_app_db`: Calibre-Web's `app.db` (used only by the Kobo profile).
   - `kobo_user_id`: the Calibre-Web user id that owns the Kobo (used only by the Kobo profile).
   - Source keys (`audiobookshelf_container`, `media_watch_file`, `seerr_*`, `tiktok_collections`, `genres`, `kickstarter_enabled`). Leave a source empty to skip it.

   Scripts find the file through `KOBO_PAPER_CONFIG`, then `./config.json`, then the repo root. `config.json` is in `.gitignore`.

   For the Kickstarter source, set `KOBO_IMAP_USER` and `KOBO_IMAP_PASSWORD` in the environment. The password never goes in the config file.

3. **Fonts (optional).** The cover uses UnifrakturMaguntia and PT Serif TTF files. They are not in this repo. Put them in `<data_dir>/fonts/` (names are set by `masthead_font`, `serif_bold_font`, `serif_regular_font`). Without them the build still works and uses Pillow's built-in font.

4. **Calibre-Web Kobo Sync shelf (Kobo profile only).** Kobo Sync only offers books that are on a shelf with Kobo Sync turned on.
   - In Calibre-Web, create a shelf and turn on "Sync this shelf with Kobo".
   - Put the paper book on it. The build script re-adds the book to the first `kobo_sync` shelf on every run and clears Calibre-Web's "already synced" marker, so each refresh is offered again.
   - Calibre-Web must run with Kobo Sync enabled, and the Kobo must be pointed at it (`api_endpoint` in the Kobo's config).

5. **KEPUB note (Kobo profile only).** A Kobo handles a KEPUB better than a plain EPUB (for example, highlights survive). `scripts/kepub_ensure.py` converts the EPUB with `kepubify` inside the Calibre-Web container (the linuxserver `calibre-web` image includes it) and adds the KEPUB format to the same book. Set `library_owner` to the uid:gid that owns your library.

6. **Run once by hand.**
   ```
   .venv/bin/python scripts/kobo-interests.py          # writes interests.json
   cp curate.example.sh curate.sh                       # edit it: your LLM step
   printf 'https://example.com/an-article\n' >> ~/kobo-articles/queue.txt
   .venv/bin/python scripts/kobo-digest-build.py       # builds the EPUB, updates Calibre
   ```
   Then sync the Kobo, or open OPDS Browser on the Xteink and download the edition. To build only the EPUB without Calibre, set `"calibre_enabled": false`, or run `kobo-digest-build.py --dry-build DIR` against a folder that holds `articles/*.json`.

7. **Schedule.** `crontab.example` has the 5:15 / 5:30 / 6:00 AM lines. Edit the paths and add them to your cron table.

## Xteink X4 Classic + CrossPoint

Set this in `config.json`:

```json
{
  "reader_profile": "xteink_x4_classic",
  "calibre_enabled": true
}
```

`opencv-python-headless`/`numpy` and `yt-dlp` stay optional. Calibre keys such as `calibre_web_app_db`, `kobo_user_id` and `library_owner` are ignored by this profile.

What changes from the Kobo path:

- The cover is rendered at the X4 Classic's **480x800** panel size; the Kobo cover is 1264x1680.
- The front page is semantic HTML with **text links**. The X4 Classic is button-only and CrossPoint does not make image-only links followable, so the Kobo linked-image front page would be a dead end. In a book, open **Reader Menu -> Links and Footnotes** to pick a headline (or a "More in this edition" link in an article). "Links and Footnotes" is how CrossPoint follows all EPUB links on button devices.
- No KEPUB conversion, no Kobo Sync shelf update, and no Calibre-Web restart. `calibredb add_format` still refreshes the same Calibre book.
- No Kobo 5000-character padding in article chapters, and no stitched `frontpage_preview.jpg` (the front page is HTML, not a rendered image).
- The build writes `opds.xml` in `data_dir` next to `read-later.epub`.

### Delivery A: Calibre-Web OPDS (standard)

This reuses the Calibre + Calibre-Web setup above. Calibre-Web publishes an OPDS catalog at `http://<server>:8083/opds` (add any reverse-proxy base path in front). It uses HTTP Basic auth with your Calibre-Web username and password.

1. On the X4 Classic with CrossPoint, join your **2.4 GHz** Wi-Fi: **File Transfer -> Join Network**, pick the network, save the credentials (the screen shows the reader IP; you can edit settings from `http://<reader-ip>/settings` in a browser too).
2. On the reader: **Settings -> Connectivity -> OPDS Servers -> Add Server**. Set the name (e.g. `Morning Paper`), URL `http://<server>:8083/opds`, and your Calibre-Web username/password. (If it fails, try `/opds/` with a trailing slash. Digest auth is not supported; use Basic.)
3. On the reader's OPDS settings, optionally set the **download folder** (e.g. `/News`) and filename format. The default `author_title` saves the edition as `Articles - Read Later.epub`.
4. Each morning: wake the reader, open **File Transfer -> OPDS Browser** (on CrossPoint 2.1.0; it also appears on Home if Plugins are off and a server is saved), choose the server, open **Read Later**, and **Download**. On the X4 Classic there is no touch; use the side buttons to move and Confirm to choose.
5. The rebuilt edition has the same author/title, so it re-downloads to the same filename. CrossPoint stages the download in a `.part` file and replaces the old one only when complete, and clears that book's layout/progress cache: expect each morning's edition to start from page 1. Bookmarks and clippings live outside the book cache since CrossPoint 2.0 and should survive.

The `opds.xml` file is harmless here; Calibre-Web serves its own `/opds` catalog. Keep `calibre_enabled: true` so the Calibre library book is refreshed.

### Delivery B: static OPDS (no Calibre-Web required)

If you don't want Calibre or Calibre-Web, set `"calibre_enabled": false`. The build still writes `read-later.epub`, `cover.jpg` and `opds.xml` into `data_dir`. Serve that folder with any static HTTP server on your LAN, for example:

```
python3 -m http.server 8080 --directory ~/kobo-articles
```

Then add the catalog in CrossPoint with URL `http://<server>:8080/opds.xml`. `opds.xml` is a one-book OPDS 1.2 Atom feed whose acquisition link points at `read-later.epub` relative to the feed; CrossPoint downloads it into its OPDS download folder. There is no authentication on the static server, and it must be reachable from the reader's network. Like the Calibre-Web route, this is a pull: open OPDS Browser and download the edition each morning.

Note: the interest model's 35% reading-activity source reads Kobo progress from Calibre-Web. An X4 Classic reading CrossPoint EPUBs does not populate that, so those input weights fall back as described in step 1.

## Files

- `scripts/kobo-interests.py`: the interest model.
- `scripts/kobo-queue.py`: `kobo:` URL intake.
- `scripts/kobo-digest-build.py`: fetch, extract, build the EPUB, update Calibre, write `opds.xml` (Xteink profile).
- `scripts/kepub_ensure.py`: KEPUB conversion (Kobo profile only).
- `scripts/kobo_config.py`: shared config loader and defaults.
- `curate.example.sh`: the curation contract.
- `tests/test_smoke.py`, `tests/test_xteink.py`, `fixtures/`: smoke and Xteink tests, no network and no Calibre.

## Test

```
.venv/bin/python -m pytest
```

The smoke tests build an EPUB from two fixture articles for both `kobo` and `xteink_x4_classic` profiles.

## Open-source parts

trafilatura, ebooklib, Calibre and Calibre-Web, yt-dlp, Kobo Sync.

## License

MIT
