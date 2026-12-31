# Spine

Turn EPUBs into narrated audiobooks: a self-hosted service that voices each
chapter, and an Android app with a Spotify-style chapter player and Android
Auto support. The engine underneath is the `epub-audiobook` Python tool, which
works in two steps:

1. **Direct**: read the book and write a narration script. Every passage gets a
   speaker, an emotion, a pace, a pitch, a loudness, the pause after it, and a
   short acting note. You can do this offline with rules, or have Claude read the
   story and direct it.
2. **Narrate**: voice the script with a text-to-speech engine, one voice for the
   narrator and one per character, and build per-chapter MP3s plus a single
   M4B with chapter markers and the cover.

The script is plain JSON, so you can listen to a preview, fix a line, and
narrate again. Only changed chapters are re-narrated.

There are three ways to use it:

- **Android app + your own server** (below): tap an EPUB on your phone, it
  uploads to your server, chapters show up as they're narrated, and you listen
  in a music-app style player that also works in Android Auto.
- **Command line** on your computer: `epub-audiobook make book.epub -o mybook`.
- **The service on its own**, through its small HTTP API.

## Android app and server

### 1. Run the server

On any always-on machine (home PC, NAS, mini PC, cloud VM). With Docker:

```bash
echo "AUDIOBOOK_TOKEN=$(openssl rand -hex 24)" > .env    # the app needs this token
docker compose up -d --build                             # serves on port 8750, books in ./library
```

Or without Docker:

```bash
pip install -e ".[kokoro,server]" && epub-audiobook fetch-models
AUDIOBOOK_TOKEN=<long secret> epub-audiobook serve --data ./library --port 8750
```

Options: `--voice am_michael`, `--director claude` (then make Claude
credentials available to the server), `--quality int8` for slower machines,
`--no-m4b` to skip the whole-book file. The server listens on `$PORT` when a
host sets it, and `/healthz` answers without a token for health checks.
One book is narrated at a time, chapter 1 first, so you can start listening
within a minute or two. Interrupted work resumes when the server restarts.

#### Or run it on your Mac (free)

Since the app keeps chapters on your phone, the Mac only needs to be on while
a book is being narrated and downloaded. On Apple Silicon it narrates faster
than the cloud options. You need [Homebrew](https://brew.sh); then, in Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/ygyash/Spine/main/deploy/mac/setup.sh | bash
```

It installs Python, ffmpeg and the server into `~/spine`, creates a token,
starts the server now and at every login, and prints the address and token for
the app. If macOS asks whether Python may accept incoming connections, choose
**Allow**. Run the same command again to update.

- **Reaching it from the phone:** at home, use the `http://<mac-ip>:8750`
  address it prints (phone and Mac on the same Wi-Fi). For a fixed address that
  also works away from home, install [Tailscale](https://tailscale.com) (free
  for personal use) on the Mac and the phone; the script then prints a
  Tailscale address too.
- **Sleep:** while a book is being narrated the server keeps the Mac from idle
  sleep, but closing the lid still sleeps it (unless it's on power with an
  external display). Narration picks up where it stopped when the Mac wakes.
- **Logs and stopping:** logs are in `~/spine/logs/server.log`. To stop it for
  good: `launchctl bootout gui/$(id -u)/io.github.ygyash.spine`.

#### Or run it free on Oracle Cloud

Oracle Cloud's Always Free tier includes an ARM server with 2 cores and 12 GB
of memory, which is enough for Spine. On GitHub's 4-core ARM test machine the
server narrated about four times faster than real time, so 2 cores should
manage roughly twice real time: around 5 hours for a 10-hour book, with
chapter 1 ready within minutes.

1. **Sign up** at [cloud.oracle.com/free](https://cloud.oracle.com/free). Pick a
   home region near you (for example India South, Hyderabad, or India West,
   Mumbai): free servers only run in your home region, and it can't be changed later.
2. **Create the server:** Compute → Instances → Create instance.
   - Image: **Canonical Ubuntu 24.04**
   - Shape: **Ampere, VM.Standard.A1.Flex**, 2 OCPUs and 12 GB memory
   - Keep "assign a public IPv4 address" on, and download the SSH key it offers.
   - If it says "out of host capacity", pick another availability domain or try again later.
3. **Open the web ports:** on the instance page, open its subnet's **Security
   List** and add two ingress rules: source `0.0.0.0/0`, TCP, destination port
   `80`, and the same for `443`.
4. **Run the setup** from your computer:

   ```bash
   ssh -i <downloaded-key> ubuntu@<server-ip>
   curl -fsSL https://raw.githubusercontent.com/ygyash/Spine/main/deploy/oracle/setup.sh | bash
   ```

   It installs Docker, starts the server behind HTTPS with a free certificate
   for `<your-ip>.sslip.io` (no domain needed), creates a token, and prints the
   address and token at the end. The first build takes 10 to 20 minutes.
5. Enter that address and token in the app's Settings.

Run the same command again later to update to the newest code; your books and
token stay. Oracle says it may reclaim free servers that stay idle for a week
(low processor, network and memory use), so a server that narrates now and
then is safer than one left unused for long. Your downloaded chapters stay on
your phone either way.

#### Or run it on Railway

The repo is ready for [Railway](https://railway.com) (it has a `railway.toml`
and the Dockerfile reads Railway's `PORT`). In the Railway dashboard:

1. **New Project → Deploy from GitHub repo**, pick `Spine`. Railway builds the
   Dockerfile (the first build takes a few minutes; it downloads the voice model).
2. In the service's **Variables**, add
   - `AUDIOBOOK_TOKEN` = a long random secret (for example the output of `openssl rand -hex 24`)
   - `AUDIOBOOK_ARGS` = `--quality int8 --no-m4b` (smaller model, and no whole-book M4B, which the app doesn't use)
3. Add a **Volume** to the service with mount path `/data`, so books survive redeploys.
4. **Settings → Networking → Generate Domain**, and put that `https://…up.railway.app`
   address and the token in the app's Settings.

Railway needs the Hobby plan ($5 a month, which includes $5 of usage); the
free plan's 0.5 GB memory is too small for the voice model. Narration is the
expensive part: as a rough estimate from Railway's per-second prices, a
10-hour book costs about 50 US cents of compute. The server frees the voice
model when it's idle, so an idle server costs little. Each 10-hour book takes
about 300 MB of the Hobby plan's 5 GB volume. Pushes to `main` redeploy
automatically.

To reach a home server away from home, put the machine on [Tailscale](https://tailscale.com)
(free for personal use) and use its Tailscale address in the app, or put it
behind a Cloudflare Tunnel with HTTPS. Don't expose port 8750 to the internet
without HTTPS.

### 2. Install the app

Download the newest app on your phone:
**https://github.com/ygyash/Spine/releases/latest/download/Spine.apk**

Open the downloaded file to install it (Android asks once to allow installs
from your browser or file app). Each new version of the app is published as a
[release](https://github.com/ygyash/Spine/releases), and the same link always
gives the newest one; installing it updates the app in place and keeps your
books. To build it yourself, open `android/` in Android Studio, or run
`./gradlew assembleDebug` there.

The app is signed with a fixed key that lives in this repo so updates install
over each other. That's fine for your own phone; before sharing the app with
others, sign it with a private key instead.

Open the app, tap the settings icon, and enter the server address (for example
`http://192.168.1.20:8750`) and the token. **Test connection** checks both.

#### Releasing a new version of the app

Releases come from release branches, not from `main`. Merging to `main` builds
and tests the app but publishes nothing. When `main` is ready, cut a branch
named `release/<major>.<minor>` from it and push it:

```sh
git checkout main && git pull
git checkout -b release/0.4
git push -u origin release/0.4
```

GitHub then builds the APK and publishes release `app-v0.4.0`, marked as the
latest, so the download link above gives it. To ship a fix in that version,
merge it to `main`, cherry-pick it onto `release/0.4` and push: each push to the
branch publishes the next patch (`app-v0.4.1`, `app-v0.4.2`, ...). For the next
version, cut `release/0.5` from `main`. A fix pushed to an older release branch
is published too, but the latest link stays on the newest version. Builds from
`main` and pull requests are kept as the `spine-debug-apk`
artifact on their run in the Actions tab.

### 3. Use it

- Tap any `.epub` in Files, Drive or your downloads and choose **Spine**,
  or share an EPUB to it, or tap **Add EPUB** in the app.
- The book appears in your library with its cover. Each chapter downloads
  to your phone as soon as the server finishes it, and plays from the phone,
  so listening works offline, in the car or on a flight. You can start chapter
  1 while the rest are still being made. (A chapter you tap before its
  download finishes plays from the server for that once.)
- Downloads run in the background, also when the app is closed, and check
  for new chapters every 15 minutes. Settings has a "Download only on Wi-Fi"
  switch and shows how much space your books use.
- To save space, a chapter's audio is removed from the phone once you've
  listened to it to the end (turn this off in Settings with "Remove chapters
  after listening"). Each chapter's ⋮ menu can also remove it by hand or
  download it again, and the book menu can remove all of a book's audio from
  the phone. A removed chapter still plays, streamed from the server.
- The book page works like an album page: big play button that resumes where
  you stopped, then the chapter list. The player has 10 s back, 30 s forward,
  chapter skip, speed (0.8× to 2×) and a sleep timer (minutes or end of
  chapter). Your place in every book is remembered.
- Playback continues in the background with lock-screen and Bluetooth
  controls. The server is only needed to narrate new books and to deliver
  chapters; books already on your phone play with the server off.

### Android Auto

The app is an Android Auto media app: in the car, open **Spine** to see
your books as a grid, pick one, then a chapter. Play, pause, skip and seek
work from the car screen and steering wheel, and it resumes the last book.

Android Auto only shows apps installed from the Play Store, unless you allow
others once: in the Android Auto settings on your phone, tap **Version** ten
times to unlock developer settings, open the three-dot menu, choose
**Developer settings**, and turn on **Unknown sources**. Then reconnect to the
car.

### Server API

All requests need `Authorization: Bearer <token>` (or `?token=` on audio and
cover links).

| Method | Path | |
|---|---|---|
| GET | `/api/health` | check the server and token |
| POST | `/api/books` | upload, form field `file` (the same file twice gives the same book) |
| GET | `/api/books` | library |
| GET | `/api/books/{id}` | book with each chapter's status: queued, narrating, ready |
| GET | `/api/books/{id}/cover` | cover image |
| GET | `/api/books/{id}/chapters/{n}/audio` | chapter MP3 (the app downloads these) |
| GET | `/api/books/{id}/m4b` | the whole book once it's finished |
| DELETE | `/api/books/{id}` | remove a book and its audio |

## Command line setup

Needs Python 3.10+ and ffmpeg (`brew install ffmpeg` or `sudo apt install ffmpeg`).

```bash
cd audiobook-creator
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[kokoro]"          # add ,claude  ,edge  ,openai  or use [all]
epub-audiobook fetch-models          # free Kokoro voice model, about 340 MB, into ~/.cache/epub-audiobook
                                     # (--quality int8 gets a 120 MB model that runs faster)
```

## Quick start

```bash
epub-audiobook inspect book.epub                     # chapters found, word counts, rough length
epub-audiobook make book.epub -o mybook              # both steps with the defaults
```

Output in `mybook/`:

| Path | What it is |
|---|---|
| `script/001.json` ... | the directed script, one file per chapter |
| `cast.json` | speakers found, their guessed gender, and the voice you pick for each |
| `mp3/001 - Chapter 1.mp3` ... | one tagged MP3 per chapter, with cover art |
| `<Title>.m4b` | the whole book with chapter markers, for Apple Books, BookPlayer and most audiobook apps |
| `work/*.flac` | lossless chapter audio, used to resume; delete it when you're done |

## The usual workflow

```bash
# 1. Direct. Offline rules:
epub-audiobook direct book.epub -o mybook
#    ...or let Claude read the story (better at who is speaking and at mood):
epub-audiobook direct book.epub -o mybook --director claude --chapters 1-2

# 2. Listen to how the first 40 passages of chapter 1 sound
epub-audiobook narrate mybook --chapters 1 --preview 40      # writes mybook/preview.mp3

# 3. Adjust: edit cast.json voices, or any line in script/*.json, then narrate everything
epub-audiobook narrate mybook
```

Stop at any time with Ctrl+C. Running the same command again skips chapters
that are already done.

## Directing (step 1)

`--director heuristic` (default, offline, free)
: Splits quotes from narration, finds the speaker from tags like
  `"…," said Mira` or `Tomas replied`, follows two people taking turns,
  resolves "she said" to the last woman speaking, guesses genders from
  pronouns, reads speech verbs (*whispered* → whisper, *shouted* → angry,
  *sobbed* → sad), and punctuation (`!` → excited, `...` → hesitant), marks
  italic inner thoughts, and adds longer pauses at headings and scene breaks.

`--director claude`
: Claude reads each chapter in batches with the cast so far and returns labels
  for every passage, including an acting note like "barely holding back tears".
  The book's words are never sent back by the model, only labels, so no text
  can be changed or dropped. If a batch fails, those passages fall back to the
  offline rules. Credentials come from your own environment:

  ```bash
  ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
  ```

  Defaults: model `claude-opus-5-6` (`--model` to change; this model needs your
  Claude organization to allow 30-day data retention), `--effort low`. The run
  prints the tokens used; try `--chapters 1` first to see the cost for your book.

`--director none`
: Plain single-voice reading with natural pauses only.

### Script format

```json
{"id": "c2-s3", "text": "“Do you hear that?”", "kind": "dialogue", "speaker": "Mira",
 "emotion": "whisper", "pace": "normal", "pitch": "normal", "volume": "soft",
 "pause_after_ms": 150, "emphasis": [], "direction": ""}
```

- `kind`: narration, dialogue, thought, heading
- `emotion`: neutral, warm, happy, excited, playful, wonder, sad, solemn, tense,
  fearful, angry, urgent, hesitant, whisper
- `pace` slow/normal/fast, `pitch` low/normal/high, `volume` soft/normal/loud
- Unknown values are treated as the default, so a typo can't break a run.

### Cast

`cast.json` lists every speaker. Leave `voice` empty to auto-assign by gender, or
set one (see `epub-audiobook voices --engine kokoro`). Running `direct` again
keeps the voices you picked. `--single-voice` makes the narrator voice everyone.

## Narrating (step 2)

| Engine | Cost | How intonation is applied |
|---|---|---|
| `kokoro` (default) | free, offline | per-passage voice and speed; emotion pitch and loudness applied after synthesis |
| `edge` | free, needs internet | Microsoft Edge neural voices with per-passage rate, pitch and volume |
| `openai` | paid, reads `OPENAI_API_KEY` | `gpt-4o-mini-tts` follows the acting note for each passage, the most expressive option |

Useful options:

```
--voice af_heart        narrator voice (Kokoro: af_heart, am_michael, bf_emma, bm_george, ...)
--speed 1.1             overall speed
--expressiveness 1.5    how strongly emotions change the voice (0 flat, 1 default, 2 theatrical)
--no-pitch              keep the voice's natural pitch (Kokoro)
--format m4b            only the M4B (default: mp3,m4b)
--bitrate 96k           default 64k, plenty for speech
--loudness -18          target loudness in LUFS for every chapter
--force                 narrate again even if nothing changed
```

Speed guide: in my test on a 4-core machine, Kokoro narrated about twice as
fast as real time, so a 10-hour book takes around 5 hours there. Chapters are
saved as they finish, so you can stop and resume.

## Tests

```bash
pip install -e ".[server]" pytest && pytest -q     # offline: no network, keys or models needed
python tests/make_sample_epub.py sample.epub && epub-audiobook make sample.epub -o sample
```

## Notes and limits

- DRM-protected EPUBs can't be read; DRM-free ones (Project Gutenberg,
  Standard Ebooks, your own) work.
- Speaker detection by rules is good on conventional dialogue tags and weaker
  on long untagged exchanges; Claude directing is the fix there.
- Kokoro can't truly whisper or shout; it gets quieter, slower and lower, or
  faster and louder. The OpenAI engine performs the acting notes.
