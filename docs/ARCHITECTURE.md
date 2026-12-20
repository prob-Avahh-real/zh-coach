# Architecture & engineering constraints

(Engineering notes for whoever touches this repo next. Product overview lives in `README.md`.)

## Target platforms (purpose-based decision)

| Platform | How | Status |
|---|---|---|
| Mobile web | Single page, phone browser, add-to-home-screen friendly | Primary deliverable |
| Watch / narrow screen | `@media` layout (280px verified, no horizontal overflow) | Supported |
| Smart microphone | Browser `SpeechRecognition` `zh-CN` | Supported (Safari/Chrome) |
| Smart headphones | `speechSynthesis` playback | Supported |
| iOS / Android APK | **Not built** | Needs a long-running LLM backend + key; an APK without it is a dead shell |

The value is server-side (correction, judging, scheduling), not an offline UI. Revisit packaging only after local small-model inference exists.

## Layering rules

- `coach_engine.engine.CoachEngine` is the only orchestrator (briefing → role-play → correction → SRS). `zh_coach.coach.Coach` is a thin Mandarin adapter. `server.py` and `cli.py` adapt; they must not copy policy.
- `llm.py` is the only LLM network boundary. Speech uses the CoachEngine plugin port (`coach_engine.speech`) and may call brynn-tts `POST /synthesize` only when `ZH_COACH_TTS_URL` is set. `store.py` is the only disk boundary. Nothing else writes files.
- The speech plugin must not call womenSci, kepu-video, or video-audiobook.
- Every model output passes through `schema.py`. Missing required field -> one repair attempt -> `CoachError(kind="model_output")` with an excerpt. Never treat bad output as success.
- Level differences live in `levels.py`. Do not write `if level == "hsk1"` in prompts or JS.
- Adding a UI type or scenario = adding data/policy. Changing the pipeline requires updating `test_coach.py` and `test_schema.py` in the same commit.
- Scenario JSON `id` must equal the file name; `validate_scenario` checks the whole library at startup and reports every problem with its file name.

## Test matrix

| Change | Must run |
|---|---|
| prompt / schema | `pytest` + `scripts/live_smoke.py` (read the real output) |
| srs / scheduling | `test_srs.py` + `test_coach.py::test_review_flow` |
| kernel / eval / speech | `test_engine.py` + `test_eval.py` + `test_speech.py` + `python -m coach_engine.eval` |
| front-end rendering | `npm test` + open the page in a browser and check `hidden`/`offsetHeight` **and** a screenshot — `innerText` still returns text for `display:none` elements |
| new scenario | library validation in `test_scenario.py` + `zh-coach scenarios` |

## State

`~/.zh-coach/` (override with `ZH_COACH_HOME`): `state.json` (cards + profile), `sessions/<id>.json` (full session, resumable). Writes are atomic (`tmp` + `os.replace`).

## Known sharp edges

- `response_format: json_object` is supported by DeepSeek/OpenAI but not by every OpenAI-compatible server. The client degrades gracefully (the parser still finds JSON), but the `json_mode` flag exists if a provider rejects the field.
- `speechSynthesis` needs a user gesture on iOS Safari; the 🔊 buttons satisfy that, auto-play of the first demo line may be silent until first interaction.
- `SpeechRecognition` requires HTTPS or localhost. On a LAN address over plain HTTP the mic button is hidden on iOS.
