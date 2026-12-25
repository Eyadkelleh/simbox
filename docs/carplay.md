# CarPlay simulator sessions

Simbox can show and drive the iPhone screen. This page covers the CarPlay display: a second, external simulator screen, usually 800×480.

This first integration is a contract. Callers talk to sessions, profiles, and a backend protocol. Engines plug in behind that protocol. No backend in this tree currently returns a CarPlay frame on Linux.

## What works

- `simbox carplay backends` lists `linux-x86sim` and `mac-sim` and whether each can attach a display.
- `simbox carplay profiles` lists display sizes and app profiles. Charge a Smile (`com.vibecoding.cas`) is the first app.
- `simbox carplay start` creates an isolated session with its own id, lease token, loopback port, and workdir under `$SIMBOX_HOME/carplay`.
- Several sessions can run at once, up to 32. Stop or lease expiry removes the workdir and frees the port.
- `simbox carplay serve` exposes the same operations as loopback JSON HTTP.
- Extra display sizes and apps load from `$SIMBOX_HOME/carplay/displays/*.toml` and `$SIMBOX_HOME/carplay/apps/*.toml`.

Built-in display profiles:

| Id | Size | Scale |
| --- | --- | --- |
| `default` | 800×480 | 2 |
| `compact` | 748×456 | 2 |
| `portrait` | 768×1024 | 2 |
| `wide` | 1920×720 | 3 |

## What is stubbed

- **Linux x86Sim.** x86Sim still documents no external displays or CarPlay. `simfb` creates integrated displays only. `set_carplay_state` returns `ENOTSUP`. The `linux-x86sim` backend reports that gap. `enable`, `screenshot`, and `tap` fail. They do not write a placeholder PNG.
- **Mac iOS Simulator.** `mac-sim` is a real adapter: on Darwin with `xcrun` it enumerates displays with `simctl`, treats a connected CarPlay (or CarPlay-sized TVOut) screen as attached, and captures with `simctl io screenshot --display=CarPlay`. This Linux tree cannot live-test that path. Enabling CarPlay still depends on Simulator's I/O menu or an external tool such as `serve-carplay`. `simctl` has no public CarPlay tap; tap needs `serve-carplay` on `PATH`.
- **MCP.** There is no CarPlay MCP tool yet. Agents should use the CLI with `--json` or the HTTP API below.

## How the pieces fit

```
CLI / HTTP
    │
SessionManager  leases, ports, workdirs, TTL cleanup
    │
CarPlayBackend  probe, list_displays, enable, capture, tap
    ├── linux-x86sim
    ├── mac-sim
    └── your backend, after register_backend()
```

Profiles sit beside the session manager. A session stores profile ids, so a new size or app does not need a code change.

## CLI

```bash
simbox carplay backends --json
simbox carplay profiles --json
simbox carplay start --app charge-a-smile --display default --json
simbox carplay enable SESSION --lease TOKEN --json
simbox carplay screenshot SESSION -o carplay.png --lease TOKEN
simbox carplay tap SESSION 400 240 --lease TOKEN
simbox carplay stop SESSION --lease TOKEN
simbox carplay serve --host 127.0.0.1 --port 8765
```

`enable` is the attach step. `start` only reserves isolation. On this Linux host, `enable` fails until a backend can attach a CarPlay display.

## HTTP for agents

Start the server, then call JSON endpoints. Bind address must be loopback.

```bash
simbox carplay serve --port 8765
curl -s http://127.0.0.1:8765/v1/health
curl -s http://127.0.0.1:8765/v1/backends
curl -s http://127.0.0.1:8765/v1/profiles
curl -s -X POST http://127.0.0.1:8765/v1/sessions \
  -H 'Content-Type: application/json' \
  -d '{"backend":"auto","app":"charge-a-smile","display":"default"}'
```

Session mutations send the lease token as `X-Simbox-Lease`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/v1/health` | Liveness |
| `GET` | `/v1/backends` | Backend capabilities |
| `GET` | `/v1/profiles` | Display and app profiles |
| `GET` `POST` | `/v1/sessions` | List or start |
| `GET` `DELETE` | `/v1/sessions/{id}` | Status or stop |
| `POST` | `/v1/sessions/{id}/enable` | Attach CarPlay |
| `POST` | `/v1/sessions/{id}/screenshot` | Capture into the session workdir |
| `POST` | `/v1/sessions/{id}/tap` | Tap `{"x": ..., "y": ...}` |

A failed attach returns HTTP 400 and `"ok": false`. The server never returns a fabricated frame.

## Add a backend

1. Implement `simbox.carplay.protocol.CarPlayBackend`.
2. `probe()` must report `can_attach_display=False` until the engine can attach a real CarPlay display.
3. `enable()` and `capture()` must raise `CarPlayError` when attach or capture is impossible. Do not write a fake PNG.
4. Call `simbox.carplay.backends.register_backend(YourBackend())` from your adapter module, then select it with `--backend your-name`.
5. Keep host commands on argv lists with timeouts. Store runtime files under the session workdir.

A Linux engine backend should stay unavailable for attach until x86Sim (or another engine) can create an external CarPlay framebuffer, export that framebuffer, and accept CarPlay HID.

## Add an app or display size

Write a TOML file. No Python change is required.

`$SIMBOX_HOME/carplay/apps/my-app.toml`:

```toml
id = "my-app"
bundle_id = "com.example.myapp"
name = "My App"
scene_delegate = "MyApp.CarPlaySceneDelegate"
launch_args = ["-uiTesting"]
```

`$SIMBOX_HOME/carplay/displays/dash.toml`:

```toml
id = "dash"
width = 1280
height = 480
scale = 2
name = "Dash"
```

Then pass `--app my-app` or `--display dash`.

## Not yet possible

- A live CarPlay framebuffer on Linux x86Sim.
- Automatic CarPlay enablement on a Mac without Simulator UI or `serve-carplay`.
- Dual phone + CarPlay streaming in the Simbox console.
- Black-frame recovery, visual baselines, and CarPlay MCP tools.
- Shipping Apple simulator binaries, entitlements, or CarPlay frameworks. Those stay on the host that already has them.
