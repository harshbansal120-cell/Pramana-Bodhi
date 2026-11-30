# Demo Mode: audio assets

The demo plays prerecorded MP3 clips. **It never calls a speech service.** The clips were generated **once**, on a developer machine, with Gnani Timbre v3.0 (the product's own TTS), then bundled with the app.

| | |
|---|---|
| Files | `frontend/public/demo/audio/*.mp3` (33 clips, about 4.4 MB), served at `/demo/audio/…` |
| Manifest | `frontend/src/demo/audio.json`. For each clip id: `src`, the exact `text` it speaks, `who`, `voice` and `lang` |
| Builder | `scripts/build_demo_audio.py` (needs `GNANI_API_KEY` in `.env`; the only step that uses a key) |

## Clips

| Ids | Speaker | Gnani voice | Language |
|---|---|---|---|
| `s-u0` … `s-u7` | Asha (student) | Riyaa | Hinglish |
| `t-u0` … `t-u2` | Sunita (teacher) | Kalpana | Hinglish |
| `p-u0` … `p-u2` | Meena (parent) | Vasudha | Hinglish |
| `s-a*`, `t-a*`, `p-a*` | Guru / Pramāṇa replies | Shivani (the product's default voice) | The reply's language (Hinglish or English) |
| `n-intro`, `n-student`, `n-teacher`, `n-parent`, `n-finale` | Narrator | Prakash | English |

**Separate voices** let a visitor hear who is talking.

**Reply clips speak the engine's own spoken form** (`res.speak`): numbers are verbalised, for example "do sau" for 200. This is exactly what the product would send to Gnani. Visitor lines are verbalised with `voice/verbalize.py`.

**Narration text** is defined in `build_demo_audio.py` (`NARRATION`). The tour popup shows the same words (`tours.js` reads them from `audio.json`).

## Regenerating

```
python scripts/build_demo_data.py      # if the data or conversations changed
python scripts/build_demo_audio.py
```

- Each file name ends in a hash of the voice, language and spoken text. Unchanged clips are not synthesised again, and files no clip uses are deleted.
- A full rebuild is about 33 short Gnani calls.

## Safety checks

- **Stale audio:** `demo.test.js` fails if any clip's `text` differs from the conversation in `data.json`, or if a file is missing. Stale audio therefore cannot ship by accident.
- **Local only:** every `src` must start with `/demo/audio/`, so clips are served by the app itself.
- **Autoplay blocked:** browsers may block audio until the visitor has clicked. The clip waits, and the popup shows **▶ Play the audio**. The tour's **Sound on/off** button mutes all clips; captions and the tour carry on.

## Licence and content

- The voices are Gnani Timbre stock voices, used under the project's Gnani account.
- All names and content are fictional.
- Check Gnani's terms before using the clips outside this project, for example in public marketing.
