# epub-audiobook

Turn an EPUB into an expressive audiobook in two steps:

1. **Direct**: read the book and write a narration script. Every passage gets a
   speaker, an emotion, a pace, a pitch, a loudness, the pause after it, and a
   short acting note. You can do this offline with rules, or have Claude read the
   story and direct it.
2. **Narrate**: voice the script with a text-to-speech engine, one voice for the
   narrator and one per character, and build per-chapter MP3s plus a single
   M4B with chapter markers and the cover.

The script is plain JSON, so you can listen to a preview, fix a line, and
narrate again. Only changed chapters are re-narrated.

## Setup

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
pip install pytest && pytest -q        # offline: no network, keys or models needed
python tests/make_sample_epub.py sample.epub && epub-audiobook make sample.epub -o sample
```

## Notes and limits

- DRM-protected EPUBs can't be read; DRM-free ones (Project Gutenberg,
  Standard Ebooks, your own) work.
- Speaker detection by rules is good on conventional dialogue tags and weaker
  on long untagged exchanges; Claude directing is the fix there.
- Kokoro can't truly whisper or shout; it gets quieter, slower and lower, or
  faster and louder. The OpenAI engine performs the acting notes.
