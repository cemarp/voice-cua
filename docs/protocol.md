# Helper protocol (v1)

`VoiceCUA.app` (Swift, bundle id `local.voicecua.helper`) owns every permission-gated job.
Python runs the models and the agent loop and needs no macOS permission.

## Transport
- Python creates a 0700 directory holding a 0600 `token` file, then runs
  `open -n -g <app> --args --dir <directory>`. The helper listens on `<directory>/s` (mode 0600).
- Newline-delimited JSON, UTF-8. One client. The helper checks the peer uid (`getpeereid`).
- First request must be `{"id":1,"op":"hello","token":"..."}`; anything else closes the connection.
- The helper exits when the client disconnects, or if no client says hello within 20 s.
- Request `{"id":N,"op":...}` -> `{"id":N,"ok":true,...}` or `{"id":N,"ok":false,"error":"code","detail":"..."}`.
- Events have no id: `{"ev":...}`. Requests that act run serially, `arm`/`halt`/`hud`/`listen_*`/`perm` never wait behind them.

## Coordinates
All frames are `[x,y,w,h]` in global points, origin top-left of the main display.

## Ops
| op | args | result |
|---|---|---|
| hello | token | version |
| perm | | ax, screen, mic, listen (bools), tap (takeover tap live), hotkey, secure_input |
| perm_request | which: ax/screen/mic | same as perm |
| arm | | epoch, secure_input. Clears the stop flag, starts a new epoch. Fails `no_tap` if the takeover tap is not live |
| halt | why | sets the stop flag |
| observe | max_nodes=1500, budget_ms=400 | snapshot, app, bundle, pid, window, frame, complete, secure_input, elements, more_above?, more_below?, scroll_frame? (the largest scrolling area) |
| shot | scope: window/display, max_side | jpeg (base64), frame (area covered), width, height |
| press | epoch, snapshot, el | method: ax/click |
| click | epoch, x, y, button=left, count=1 | |
| set_text | epoch, snapshot, el, text | focuses the field, selects all, types; method |
| type | epoch, text | |
| key | epoch, combo e.g. `cmd+shift+s`, `return` | |
| scroll | epoch, direction, amount (lines), x?, y? | |
| open_app | epoch, name | app, pid (fuzzy match on installed/running app names) |
| open_url | epoch, url (http/https only) | |
| menu | epoch, path: ["File","Export…"], exact titles apart from case and "…" | |
| apps | | running: [names], installed: [names] |
| hud | state: idle/listening/thinking/acting/confirm/done/error, text, highlight?: frame | |
| listen_start / listen_stop | | starts/ends an utterance by request (same events as the hotkey) |
| listen_mode | mode: ptt/open | open = hands-free with silence endpointing |
| transcribe_file | path | text, ms |

`elements`: `{"el":int,"role":"button","label":str,"value":str,"frame":[..],"enabled":bool,"focused":bool,"pressable":bool,"editable":bool,"secure":bool}`.
Only on-screen, interactive or text-bearing nodes. Secure fields always have value "".

## Acting rules, enforced in the helper
- Every acting op needs the current epoch and a clear stop flag: otherwise `stopped` or `stale_epoch`. Checked before every posted event, including every typed character.
- A stale snapshot or vanished element gives `stale_element`.
- While any app holds secure keyboard entry, everything except `open_app` and `open_url` is refused with `secure_input`:
  macOS hides key presses from the takeover tap then, so the keyboard could not stop the agent.
- Typing stops with `not_focused` if another app comes to the front.
- `press` and `menu` may return `"uncertain":true` when the app did not answer within 2 s. Look at the screen; do not retry.
- Held buttons and modifiers are always released, also after a stop.

## Events
- `{"ev":"ptt","down":true|false}`: hotkey ctrl+option+space held / released.
- `{"ev":"partial","text":...}`, `{"ev":"final","text":...,"ms":N,"pcm":...}` (ms from end of speech to final text; text may be ""; pcm is the utterance as base64 16 kHz mono Int16, empty when text is).
- `{"ev":"takeover","why":"mouse"|"key"|"scroll"|"click"}`: real user input while armed; the stop flag is already set.
- `{"ev":"stop","why":"esc"}`: Esc twice within 1 s; the stop flag is already set.
- `{"ev":"error","where":...,"detail":...}`.
