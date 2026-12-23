# RemoteTerm for MeshCore Advanced

A fork of [RemoteTerm for MeshCore](https://github.com/jkingsman/Remote-Terminal-for-MeshCore) by Jack Kingsman, adding MCMP and MCOtxt text compression, AEIC image transfer, and further interoperability work with other MeshCore clients.

Backend server + browser interface for MeshCore mesh radio networks, providing a rich, web-based power-user management and messaging system through a companion radio.

Connect your radio over Serial, TCP, or BLE, and then you can:

* Send and receive DMs and channel messages
* Cache all received packets, decrypting as you gain keys
* Run multiple Python bots that can analyze messages and respond to DMs and channels
* Monitor unlimited contacts and channels (radio limits don't apply -- packets are decrypted server-side)
* Access your radio remotely over your network or VPN
* Search for hashtag channel names for channels you don't have keys for yet
* Forward packets, messages, and automatic repeater telemetry to MQTT, Home Assistant, LetsMesh, MeshRank, SQS, Apprise, etc.
* Use the more recent 1.14+ firmwares which support multibyte pathing
* Visualize the mesh as a map or node set, view repeater stats, and more!
* Inspect the radio's channel slots from the radio settings, and run firmware CLI commands on radios that have a CLI (repeater and room-server firmware; a companion radio has none and the panel says so)

For advanced setup and troubleshooting see [README_ADVANCED.md](README_ADVANCED.md). If you plan to contribute, read [CONTRIBUTING.md](CONTRIBUTING.md).

**Warning:** This app is for trusted environments only. _Do not put this on an untrusted network, or open it to the public._ You can optionally set `MESHCORE_BASIC_AUTH_USERNAME` and `MESHCORE_BASIC_AUTH_PASSWORD` for app-wide HTTP Basic auth, but that is only a coarse gate and must be paired with HTTPS. The bots can execute arbitrary Python code which means anyone who gets access to the app can, too. To completely disable the bot system, start the server with `MESHCORE_DISABLE_BOTS=true` — this prevents all bot execution and blocks bot configuration changes via the API. If you need stronger access control, consider using a reverse proxy like Nginx, or extending FastAPI; full access control and user management are outside the scope of this app.

![Screenshot of the application's web interface](app_screenshot.png)

> [!WARNING]
> RemoteTerm does *full* management of the radio, meaning that once a radio is connected to RemoteTerm, all contacts/channels will be imported and offloaded to RemoteTerm and the contacts actually synced to the device will be governed by RemoteTerm. This means that RemoteTerm can be a poor fit for users who are looking to swap radios in and out, maintaining radio state (favorites, channels, etc.) irrespective of app usage. Channels are kept loaded on the radio (Public first, then favorites and the most recently active, up to the slot count minus one) so the radio can decrypt and queue their messages as a fallback; set `MESHCORE_RESIDENT_CHANNELS_ENABLED=false` to wipe the slots instead.

## Requirements

- Python 3.11+
- Node.js LTS or current (20, 22, 24, 25) if you're not using a prebuilt release
- [UV](https://astral.sh/uv) package manager: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- MeshCore radio connected via USB serial, TCP, or BLE

<details>
<summary>Finding your serial port</summary>

```bash
#######
# Linux
#######
ls /dev/ttyUSB* /dev/ttyACM*

#######
# macOS
#######
ls /dev/cu.usbserial-* /dev/cu.usbmodem*

###########
# Windows
###########
# In PowerShell:
Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Caption

######
# WSL2
######
# Run this in an elevated PowerShell (not WSL) window
winget install usbipd
# restart console
# then find device ID
usbipd list
# make device shareable
usbipd bind --busid 3-8 # (or whatever the right ID is)
# attach device to WSL (run this each time you plug in the device)
usbipd attach --wsl --busid 3-8
# device will appear in WSL as /dev/ttyUSB0 or /dev/ttyACM0
```
</details>

## Install Path 1: Clone And Build

**This approach is recommended over Docker due to intermittent serial communications issues I've seen on \*nix systems.**

```bash
git clone https://github.com/tristandostaler/Remote-Terminal-for-MeshCore.git
cd Remote-Terminal-for-MeshCore

uv sync
cd frontend && npm install && npm run build && cd ..

uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Access the app at http://localhost:8000. Once the backend is running, the interactive API docs are available at http://localhost:8000/docs.

Source checkouts expect a normal frontend build in `frontend/dist`.

> [!TIP]
> Running on lightweight hardware, or just don't want to build the frontend locally? From a cloned checkout, run `python3 scripts/setup/fetch_prebuilt_frontend.py` to fetch and unpack a prebuilt frontend into `frontend/prebuilt`, then start the app normally with `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`.

> [!NOTE]
> On Linux, you can also install RemoteTerm as a persistent `systemd` service that starts on boot and restarts automatically on failure:
>
> ```bash
> bash scripts/setup/install_service.sh
> ```
>
> For the full service workflow and post-install operations, see [README_ADVANCED.md](README_ADVANCED.md).

## Install Path 2: Docker

> **Warning:** Docker has had reports intermittent issues with serial event subscriptions. The native method above is more reliable.

Local Docker builds are architecture-native by default. On Apple Silicon Macs and ARM64 Linux hosts such as Raspberry Pi, `docker compose build` / `docker compose up --build` will produce an ARM64 image unless you override the platform.

For serial-device passthrough, use rootful Docker. In practice that usually means starting the stack with `sudo docker compose ...` unless your Docker daemon is already configured for rootful access via your user/group. Rootless Docker has been observed to fail on serial-device mappings even when the compose file itself is correct.

Create a local `docker-compose.yml` in one of two ways:

1. Copy the example file and edit it by hand:

```bash
cp docker-compose.example.yml docker-compose.yml
```

2. Or generate one interactively:

```bash
bash scripts/setup/install_docker.sh
```

> The interactive generator enables a self-signed (snakeoil) TLS certificate by default. If you accept the default, the app will be served over HTTPS and the generated compose file will include certificate mounts and an SSL command override. Decline if you prefer plain HTTP or plan to terminate TLS externally.

Your local `docker-compose.yml` is gitignored so future pulls don't overwrite your Docker settings.

The guided Docker flow can collect BLE settings, but BLE access from Docker still needs manual compose customization such as Bluetooth passthrough and possibly privileged mode or host networking. If you want the simpler path for BLE, use the regular Python launch flow instead.

Then customize the local compose file for your transport and launch:

```bash
sudo docker compose up # add -d for background once you validate it's working
```

The database is stored in `./data/` (bind-mounted), so the container shares the same database as the native app.

To rebuild after pulling updates:

```bash
sudo docker compose pull
sudo docker compose up -d
```

> If you switched to a local build (`build: .` instead of `image:`), use `sudo docker compose up -d --build` instead — `pull` only fetches remote images.

The example file and setup script default to the published Docker Hub image. To build locally from your checkout instead, replace:

```yaml
image: docker.io/tristandostaler/remoteterm-meshcore:latest
```

with:

```yaml
build: .
```

Then run:

```bash
sudo docker compose up -d --build
```

The container runs as root by default for maximum serial passthrough compatibility across host setups. On Linux, if you switch between native and Docker runs, `./data` can end up root-owned. If you do not need that serial compatibility behavior, you can enable the optional `user: "${UID:-1000}:${GID:-1000}"` line in `docker-compose.yml` to keep ownership aligned with your host user.

To stop:

```bash
sudo docker compose down
```

## Install Path 3: Arch Linux (AUR)

A [`remoteterm-meshcore`](https://aur.archlinux.org/packages/remoteterm-meshcore) package is available in the AUR. Install it with an AUR helper or build it manually:

```bash
# with an AUR helper
yay -S remoteterm-meshcore

# or manually
git clone https://aur.archlinux.org/remoteterm-meshcore.git
cd remoteterm-meshcore
makepkg -si
```

Configure your radio connection, then start the service:

```bash
sudo vi /etc/remoteterm-meshcore/remoteterm.env
sudo systemctl enable --now remoteterm-meshcore
```

Access the app at http://localhost:8000.

## Install Path 4: Home Assistant

RemoteTerm can run as a Home Assistant **app** (formerly called an add-on), for a radio connected over WiFi (TCP). It opens from the Home Assistant sidebar, and Home Assistant offers new versions as they are released.

[![Open your Home Assistant instance and show the add app repository dialog with this repository pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Ftristandostaler%2FRemote-Terminal-for-MeshCore)

Click the button above, or go to **Settings → Apps → App store → ⋮ → Repositories** and add `https://github.com/tristandostaler/Remote-Terminal-for-MeshCore`. Then install **RemoteTerm for MeshCore Advanced**, set the radio's address on its **Configuration** tab, start it, and turn on **Show in sidebar**. Home Assistant builds the image on the device, which takes several minutes on a Raspberry Pi. A 64-bit system is required.

Already running it from the local apps folder? See [Moving from a local install](homeassistant/DOCS.md#moving-from-a-local-install) to keep your data.

## Standard Environment Variables

Only one transport may be active at a time. If multiple are set, the server will refuse to start.

| Variable | Default | Description |
|----------|---------|-------------|
| `MESHCORE_SERIAL_PORT` | (auto-detect) | Serial port path |
| `MESHCORE_SERIAL_BAUDRATE` | 115200 | Serial baud rate |
| `MESHCORE_TCP_HOST` | | TCP host (mutually exclusive with serial/BLE) |
| `MESHCORE_TCP_PORT` | 5000 | TCP port |
| `MESHCORE_TCP_KEEPALIVE_IDLE_SECONDS` | 30 | TCP keepalive idle time on a WiFi companion link, so a dead peer is noticed within about a minute; `0` leaves the OS default |
| `MESHCORE_RESIDENT_CHANNELS_ENABLED` | true | Keep channels loaded in the radio's slots (Public first, then favorites and the most recently active) so the radio itself decrypts and queues their messages as a fallback when raw packet pushes stall. `false` wipes every slot at startup and loads channels only when sending |
| `MESHCORE_RX_SILENCE_TIMEOUT_SECONDS` | 300 | Seconds without a raw packet from the radio before RemoteTerm probes its packet counters; a radio that heard packets it never forwarded is reconnected, then rebooted. `0` disables |
| `MESHCORE_BLE_ADDRESS` | | BLE device address (mutually exclusive with serial/TCP) |
| `MESHCORE_BLE_PIN` | | BLE PIN (required when BLE address is set) |
| `MESHCORE_LOG_LEVEL` | INFO | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `MESHCORE_DATABASE_PATH` | `data/meshcore.db` | SQLite database path. Its folder is the data folder: downloaded models and, in Docker, the build cache (`.uv-cache`) default to living beside it |
| `MESHCORE_ENABLE_AEIC` | false | Install the optional AI image codec on start (Docker / HA add-on). See [Optional: AI Image Codec](#optional-ai-image-codec-aeic) |
| `MESHCORE_AEIC_MODEL_DIR` | `data/models/aeic` | Where that codec's ~958 MB model is installed. Defaults to `models/aeic` beside the database so it survives container recreation |
| `MESHCORE_ENABLE_LLM` | false | Install the `tinyllm` bot's llama-cpp-python on start (Docker / HA add-on). See [Optional: Tiny On-Device AI Bot](#optional-tiny-on-device-ai-bot-tinyllm) |
| `MESHCORE_LLM_MODEL_DIR` | `data/models/llm` | Where the `tinyllm` bot's models are downloaded. Defaults to `models/llm` beside the database |
| `MESHCORE_LLM_DOCS_DIR` | `data/tinyllm-docs` | Markdown reference notes the `tinyllm` bot searches. Holds MeshCore, emergency and everyday reference notes, refreshed on every restart, plus a page about this node's bots; add your own `.md` files, which are kept. Defaults to `tinyllm-docs` beside the database |
| `UV_CACHE_DIR` | `data/.uv-cache` | Docker / HA add-on: where downloaded Python packages and the compiled llama.cpp are cached, so a container update reinstalls in seconds instead of recompiling. Defaults to `.uv-cache` beside the database |
| `MESHCORE_DISABLE_BOTS` | false | Disable bot system entirely (blocks execution and config; an intermediate security precaution, but not as good as basic auth) |
| `MESHCORE_BASIC_AUTH_USERNAME` | | Optional app-wide HTTP Basic auth username; must be set together with `MESHCORE_BASIC_AUTH_PASSWORD` |
| `MESHCORE_BASIC_AUTH_PASSWORD` | | Optional app-wide HTTP Basic auth password; must be set together with `MESHCORE_BASIC_AUTH_USERNAME` |
| `MESHCORE_VAPID_SUBJECT` | `mailto:noreply@meshcore.local` | Subject (`sub`) claim for Web Push VAPID tokens; must be a `mailto:` or `https:` contact. Apple's push service rejects the default `.local` domain, so iOS/Safari users must set this to a real address (e.g. `mailto:you@example.com`). |
| `MESHCORE_VIRTUAL_NODE_ENABLED` | false | Start the [virtual companion node](#virtual-companion-node-share-the-radio-with-other-meshcore-apps): a TCP server other MeshCore apps connect to as if it were the radio |
| `MESHCORE_VIRTUAL_NODE_HOST` | `0.0.0.0` | Interface the virtual node listens on |
| `MESHCORE_VIRTUAL_NODE_PORT` | 5000 | Port the virtual node listens on (the same port a WiFi companion uses) |
| `MESHCORE_VIRTUAL_NODE_READ_ONLY` | false | Refuse every command that transmits or changes radio/contact/channel state; connected apps can still read contacts, channels and live messages |
| `MESHCORE_VIRTUAL_NODE_REPLAY_LIMIT` | 1000 | How many missed messages a returning app is handed when it reconnects to the virtual node (newest first when more were missed); `0` disables replay |

On the Home Assistant add-on, `MESHCORE_AEIC_MODEL_DIR`, `MESHCORE_LLM_MODEL_DIR`, `MESHCORE_LLM_DOCS_DIR` and `UV_CACHE_DIR` are optional fields under **Show unused optional configuration options**; leave them empty to keep everything beside the database. A path set there must stay under `/app/data`, the only folder kept across add-on updates.

Common launch patterns:

```bash
# Serial (explicit port)
MESHCORE_SERIAL_PORT=/dev/ttyUSB0 uv run uvicorn app.main:app --host 0.0.0.0 --port 8000

# TCP
MESHCORE_TCP_HOST=192.168.1.100 MESHCORE_TCP_PORT=5000 uv run uvicorn app.main:app --host 0.0.0.0 --port 8000

# BLE
MESHCORE_BLE_ADDRESS=AA:BB:CC:DD:EE:FF MESHCORE_BLE_PIN=123456 uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

On Windows (PowerShell), set environment variables as a separate statement:

```powershell
$env:MESHCORE_SERIAL_PORT="COM8" # or your COM port
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

> [!WARNING]
> **Windows + MQTT fanout:** Python's default Windows event loop (ProactorEventLoop) is not compatible with the MQTT libraries used by RemoteTerm. If you configure any MQTT integration, add `--loop none` to your uvicorn command:
>
> ```powershell
> uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --loop none
> ```
>
> If you forget, the app will start normally but MQTT connections will fail and you'll see a toast in the UI with this same guidance.

If you enable Basic Auth, protect the app with HTTPS. HTTP Basic credentials are not safe on plain HTTP. Provider callbacks under `/api/hooks/*` are exempt from app-wide Basic Auth because providers cannot supply those credentials; enabled hooks enforce their own bot-specific webhook token instead. SMS keeps query-token authentication for VoIP.ms compatibility and redacts that token from access/debug logs; Twilio also uses its signed callback header. Also note that the app's permissive CORS policy is a deliberate trusted-network tradeoff, so cross-origin browser JavaScript is not a reliable way to use that Basic Auth gate.

## Optional: AI Image Codec (AEIC)

RemoteTerm can send photos two ways. The default (**Standard**) packs a 256px
greyscale AVIF/JPEG into 15–40 radio fragments and needs nothing extra. The
optional **AI reconstruction** codec turns a 512px *colour* photo into ~150 bytes
— one or two ordinary messages — and the receiver rebuilds the picture with a
neural network.

It is off by default because it is heavy, and RemoteTerm is meant to run on small
appliances. Enabling it is three steps.

### 1. Requirements

| | |
|---|---|
| Platform | **64-bit only** (x86_64 or aarch64). onnxruntime publishes no wheels for armv7/armhf/i386, so the install fails there. |
| Disk | ~120 MB of Python packages + **958 MB** of model |
| RAM | **~2.4 GiB free** while decoding a photo. Encoding needs far less (~0.4 GiB). |
| Speed | Encoding ~0.3 s; decoding ~5 s per photo on a modern CPU, slower on a Pi. |

A Raspberry Pi 4/5 with 4 GB+ works. A Pi Zero, a 32-bit OS, or a 2 GB board does
not — leave it off there and the app behaves exactly as before.

### 2. Turn on the dependencies

**Docker / docker-compose** — just set an environment variable. No rebuild, no
custom image: `run.sh` installs the dependencies on the first start after you
switch it on (~120 MB), and skips instantly on every start after that.

```yaml
services:
  remoteterm:
    environment:
      MESHCORE_ENABLE_AEIC: "true"
```

or `docker run -e MESHCORE_ENABLE_AEIC=true ...`. Accepts `true`/`1`/`yes`/`on`.
Wheels are cached in `./data/.uv-cache` (~200 MB), so recreating the container
reinstalls in seconds instead of re-downloading.

**Home Assistant add-on** — flip **`MESHCORE_ENABLE_AEIC`** in the add-on's
Configuration tab and restart.

**Clone and build:**

```bash
uv sync --extra aeic
```

**systemd installer** — installed up front, since a service shouldn't be
installing packages on boot:

```bash
MESHCORE_ENABLE_AEIC=1 bash scripts/setup/install_service.sh
```

> [!NOTE]
> If you'd rather pay the cost at image-build time than on first start, the
> Dockerfile still accepts `--build-arg ENABLE_AEIC=1` to pre-bake it. That makes
> the runtime step a no-op.

If the dependencies can't be installed — wrong architecture, no network — the app
logs a warning and **starts normally without the codec**. It will never keep your
radio offline over an optional image feature.

### 3. Download the model and turn it on

Open any conversation → the **features** button in the chat header → **Photo
codec**. The AI option shows a one-time **Download model (958 MB)** button with a
progress bar; it is fetched from
[huggingface.co/zjs81/aeic-se-onnx](https://huggingface.co/zjs81/aeic-se-onnx)
and every file is SHA-256 verified. The download is resumable, so a dropped
connection continues rather than restarting.

The model lands in `MESHCORE_AEIC_MODEL_DIR` (default `models/aeic` beside the database, i.e. `data/models/aeic`), which
is inside the mounted `data/` volume for both Docker and the Home Assistant
add-on — so it survives container recreation and is downloaded once, not per
restart.

Once it is installed, pick **AI reconstruction** for a conversation. The choice is
**per conversation**, so you can use it with one contact and leave everyone else
on Standard.

You can also drive it over the API: `GET /api/aeic/status` reports what is
missing, and `POST /api/aeic/model/download` starts the fetch.

### Things worth knowing

- **Both ends need it.** The recipient must also have the codec installed to see
  the photo; otherwise they get an unreadable `aei1:` text message. It does not
  currently interoperate with MCO Advanced clients.
- **It is lossy in an unusual way.** The receiver gets a recognisably similar
  picture, not the same pixels — that is what makes 150 bytes possible.
- **Bots can send photos too**, via `ctx.reply_image()` — see
  [app/bots/AGENTS_bots.md](app/bots/AGENTS_bots.md).
- Without the dependencies or the model, the AI option is visible but disabled and
  explains which piece is missing. Nothing else changes.

## Optional: Tiny On-Device AI Bot (`tinyllm`)

The built-in **`tinyllm`** bot answers `ask <question>` (or `ai`, `llm` or `tinyllm <question>`) on
`#bot`, `#bots` and in DMs with a small language model that runs **inside this
server**: no Ollama, no cloud API, no GPU. It ships disabled.

1. Install the optional dependency. llama-cpp-python is published as source,
   so this compiles llama.cpp once: a few minutes on a desktop, up to an hour on
   a small Pi (where memory limits it to one compile job).

   **Docker / docker-compose** — set `MESHCORE_ENABLE_LLM=true`. The server
   starts normally and the compile runs **in the background** (the radio stays
   online); the bot answers "still being installed" until it finishes. The
   build is cached in `./data/.uv-cache`, so recreating the container reinstalls
   in seconds. To pay the cost at image build instead:
   `docker build --build-arg ENABLE_LLM=1 .`

   **Home Assistant add-on** — switch on **`MESHCORE_ENABLE_LLM`** in the
   Configuration tab and restart.

   **Clone and build:**

   ```bash
   uv sync --extra llm              # or: uv sync --extra aeic --extra llm
   ```

   `uv sync` removes extras you don't name, so list every extra you use.

2. Open **Bots → tinyllm → Settings** and pick a model. Each option shows its
   download size, the RAM it uses while loaded, and rough speed and quality:

   | Model | Download | RAM | Notes |
   |---|---|---|---|
   | SmolLM2 135M (Q4, smallest) | 105 MB | ~180 MB | Toy, lightest; for 1 GB Pis |
   | SmolLM2 135M | 145 MB | ~210 MB | Toy, very fast |
   | Gemma 3 270M | 292 MB | ~450 MB | Short friendly chat |
   | LFM2 350M | 229 MB | ~350 MB | Very fast; better than its size |
   | LFM2.5 350M | 229 MB | ~350 MB | Newer LFM2 350M; follows instructions well |
   | SmolLM2 360M | 386 MB | ~550 MB | Decent small talk |
   | LFM2 700M | 469 MB | ~600 MB | Quick, sensible short answers |
   | Luth LFM2 700M | 469 MB | ~600 MB | LFM2 700M trained further on French |
   | Qwen3 0.6B | 397 MB | ~600 MB | Newer generation of the default; can think first |
   | **Qwen2.5 0.5B** (default) | 491 MB | ~650 MB | Best of the tiny tier |
   | TinyLlama 1.1B Chat | 669 MB | ~800 MB | Chatty, often wrong |
   | Qwen2.5 0.5B (Q8) | 676 MB | ~850 MB | The default, slightly sharper |
   | LFM2 1.2B | 731 MB | ~900 MB | 1B-class at near-0.5B speed; good Pi 5 pick |
   | Gemma 3 1B | 806 MB | ~1.0 GB | Fluent and friendly |
   | Llama 3.2 1B | 808 MB | ~1.1 GB | Smarter; Pi 5 or better |
   | Granite 3.1 1B-A400M | 822 MB | ~1.0 GB | Mixture-of-experts: 0.5B-like speed |
   | SmolLM2 1.7B | 1.1 GB | ~1.3 GB | Solid small talk; English only |
   | Qwen2.5 1.5B | 1.1 GB | ~1.5 GB | Most capable that runs on a Pi |
   | Llama 3.2 3B | 2.0 GB | ~2.3 GB | Broad knowledge; x86 only |
   | Qwen2.5 3B | 2.1 GB | ~2.4 GB | Strong, multilingual; x86 only |
   | Phi-4 mini | 2.5 GB | ~2.9 GB | Most capable; x86 only |

   The three x86-only models are not offered on a Pi or other ARM server.

   A **Custom** option takes any GGUF chat model from Hugging Face.

   Qwen3 0.6B can reason step by step before it answers. **Thinking** (shown
   when that model is selected, off by default) sets for how long; the
   reasoning is never sent. It is slower, and if it runs too long the bot
   answers without it. Raise the context size along with it.

   Downloaded models stay on the server's disk after you switch. **Downloaded
   models**, at the end of the bot's settings, lists them with their sizes and
   deletes the ones you no longer use. The model an enabled bot is set to is
   kept: save another one first.

   Each model comes with its own **system prompt**, sized to what it can
   follow (the smallest ones get a single plain instruction: told more, they
   tend to repeat it back). It is shown in the model's details, and with
   **System prompt: Match the selected model** (the default) switching models
   switches the prompt. Pick **Custom** to write your own; it is then kept
   whatever model you choose. Answers are capped in code to **Max messages
   per answer** (default 1), cut back to whole sentences.

   In a **DM** the bot remembers the conversation: the last **DM memory**
   messages (default 10; 0 turns it off) go to the model with each new
   question, so follow-ups work. They are read back from the DM conversation
   itself (the stored messages), so memory survives restarts; ordinary chat
   with that contact is ignored. A conversation starts over after an hour of
   silence or when you send `ask reset`. Channels and rooms are never
   remembered.

   The model cannot run the other bots, but it can point to them. When words
   of the question match bots that are on, the model gets those bots as tools
   and decides: `ask weather in Montreal` gets `send: wx Montreal`, while
   `ask how does weather work` gets the model's own answer. The list comes
   from the bots themselves, so your own bots count too, by their commands;
   add `topics` to a bot's `BOT_META` for other words. Private bots are never
   suggested. A tiny model sometimes misses and answers by itself; Qwen3 with
   **Thinking** on chooses best. Turn it off with **Let the model point to
   other bots**.

   **Reference notes.** For knowledge questions the bot searches a folder of
   markdown files, `tinyllm-docs` beside the database (in the add-on's config
   folder on Home Assistant), and gives the best-matching sections to the
   model. It ships with MeshCore basics, a regions guide (add, remove, allow
   or block flooding, home region) and MeshCore's own CLI command reference and
   FAQ, antennas, repeater placement and power, plus emergency notes for when
   the mesh works but the internet does not: first aid and psychological first
   aid, water and food, power and severe-weather safety, emergency radio
   frequencies and signals, and outdoor navigation; and everyday references
   for when there is no internet: RemoteTerm's own documentation, Raspberry Pi
   and Linux troubleshooting, electronics and power math, unit conversions,
   reading the weather, world capitals, currencies and phone codes, food
   preservation, gardening, bike repair and sewing, mesh etiquette, a French /
   English glossary, Morse, Q-codes, time zones, car and home repairs, knots
   and cooking basics. For exact arithmetic and unit conversion, enable the
   offline `calc` bot (`calc 2*(3+4)`, `convert 10 mi to km`).
   The bot also keeps a page about this node's own enabled bots, so "how do I
   get the weather?" names the right command; a bot marked **Private** in its
   editor still answers but is left out of that page and of `help` / `bots`. These are general
   guidance, not medical training -- a tiny model can garble numbers, so keep a
   printed first-aid manual too. Those shipped files are refreshed from the release on every restart
   (so edits to them do not last); add your own `.md` files next to them,
   which are never touched -- every heading starts a searchable section. The search is
   plain keyword matching (no second model, no extra RAM), which is what
   "what's the command for X" questions need. A section is only used when it
   matches enough of the question's words -- one shared word such as "power"
   in "what is the power of love?" is not enough -- so notes stay out of
   unrelated questions. The notes can be about anything, not just MeshCore.
   The notes get better with use: `missed-questions.txt` in the same folder
   lists the questions that found no notes, most asked first (an admin can
   also DM `ask missed`), so you know what to write next, and `synonyms.txt`
   (yours, never overwritten) groups words that mean the same thing, such as
   `wardrive, wardriving`, so a question phrased differently from the notes
   still finds them.
   The notes are capped at about 700 characters per question by default (**Most
   reference notes per question**): the model reads them before answering, and
   on a Pi that reading is most of the wait, so a bigger cap means fuller but
   slower answers. The Test tab's logs show the notes size, search time and
   model time for each question.
   **Ask the model whether the notes fit** adds a quick yes/no from the model
   before using them, to filter matches that share words but not meaning; it
   costs a short extra model pass and suits Qwen2.5 1.5B / Llama 3.2 1B best.

   **Context size** (512 / 1024 / 2048 tokens) is how much the model reads at
   once: the prompt, the question, DM history and reference notes share it.
   Bigger fits more notes and history but costs memory and, on a Pi, answer
   time.

   Prompts can use **placeholders**: `{radio_name}` (this radio's name),
   `{sender}`, `{time}` and `{date}`. The bigger models' default prompts use
   them to know who and where they are; the tiny ones' stay bare.

3. Enable the bot. The first question downloads the model (once, into
   `MESHCORE_LLM_MODEL_DIR`, default `models/llm` beside the database) and loads it in the
   background; `ask` alone reports progress. Each bot run is limited by the
   bot's **Time limit** (Settings tab, Limits; 30 s for `tinyllm`, 10 s for
   other bots, up to 120 s), and the answer is fitted inside it: reading the
   question and notes first, then writing until **Finish answering this many
   seconds before the Time limit** (3 s by default: with 2 and a 30 s limit the
   answer has at most 28 s), counted from the moment the question arrived,
   after which whatever was produced is sent. Only DMs remember earlier messages; in a
   channel or room every question is answered on its own.

Tiny models are chatty and often wrong. Treat the answers as entertainment.

### Low-memory hardware (Pi 3, Pi Zero 2 W, 1-2 GB Pi 4)

- **The compile is the heavy part, not the model.** Building llama.cpp peaks at
  ~700 MB per compiler process. `run.sh` runs one compile job per ~800 MB free
  (at least one), at the lowest CPU and disk priority, and warns when less than
  900 MB is free. Set `CMAKE_BUILD_PARALLEL_LEVEL=1` to force a single job. It
  happens once: the result is cached beside the database (see above). On a 512 MB
  board, pre-bake instead: `docker build --build-arg ENABLE_LLM=1` on a bigger
  machine.
- **A model that won't fit is refused, not loaded.** Before loading, the bot
  checks free memory (and the container's memory limit) for the model file plus
  ~190 MB of headroom, and answers "not enough free memory… pick a smaller
  model" instead of letting the OOM killer take the whole server down.
- **The smallest model needs ~180 MB**, and most of that is the model file
  memory-mapped from disk, which Linux can drop under pressure. Only ~50 MB is
  memory nothing else can reclaim.
- **No second copy of the model on ARM.** On a Pi 5 (and other ARM CPUs with
  dot-product instructions) llama.cpp normally rearranges the weights into a
  faster layout at load time, keeping a second, unreclaimable copy of the whole
  model in memory. The bot turns that off. If you have RAM to spare, the
  **Faster ARM weight layout** setting turns it back on for quicker answers;
  the memory check then counts the model twice.
- **The model runs in its own process**, marked as the first thing the kernel
  kills when memory runs out. If that happens, the bot replies that the model
  was stopped for lack of memory and the radio server keeps running; the next
  question reloads it.
- **The model is unloaded when idle.** After 5 minutes with no questions
  (setting: *Unload the model after*) its memory is freed entirely; the next
  question reloads it, typically in well under a second once the file is in
  the page cache, a few seconds from an SD card, and still answers in the same
  reply. Set it to 0 to hold the memory only while an answer is being written.
- **CPU threads default to half the cores**, so a Pi on a marginal power supply
  isn't pinned at 100% (a common cause of brown-out reboots that look like
  crashes).

## Virtual Companion Node: Share The Radio With Other MeshCore Apps

A companion radio only talks to one host at a time, and RemoteTerm is that
host. The virtual companion node lets other MeshCore apps use the radio anyway:
RemoteTerm opens a TCP server that speaks the companion wire protocol (the same
one a WiFi companion speaks on port 5000), and apps connect to *RemoteTerm* as if
it were the radio. It is the same idea as MeshMonitor's Virtual Node.

```bash
MESHCORE_VIRTUAL_NODE_ENABLED=true uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then, in the MeshCore mobile app pick the TCP/WiFi connection and enter the
server's IP with port `5000`; with meshcore-cli use `meshcore-cli -t <server-ip>`;
the Home Assistant MeshCore integration takes the same host and port. Several
apps can be connected at once. Docker users need to publish the port
(`-p 5000:5000`), and the port can be changed with `MESHCORE_VIRTUAL_NODE_PORT`.
In the Home Assistant add-on, switch on `MESHCORE_VIRTUAL_NODE_ENABLED` in the
add-on options and pick the host port for "Virtual MeshCore companion node"
under the add-on's **Network** section (default 5000; clear it to keep the port
closed).

An app that reconnects picks up where it left off. The node remembers each app
(by the name it announces plus the address it connects from) and, on its next
connection, replays the incoming messages it missed, oldest first, up to
`MESHCORE_VIRTUAL_NODE_REPLAY_LIMIT` (1000 by default; when more were missed the
newest ones win so the app lands on the present). An app connecting for the
first time starts at the present rather than being flooded with history. This
identity is a heuristic: two devices running the same app from the same address
share a cursor, and a device that changes address starts over.

What it does for the radio:

- **Answers from RemoteTerm's own state** — identity, the *whole* contact list
  (the server keeps far more contacts than the radio can hold), channels, the
  clock, battery, every incoming message and the history a reconnecting app
  missed — so the traffic apps generate on connect and while browsing never
  reaches the radio.
- **Caches read-only device queries** for 30 seconds, so several apps polling the
  same thing cost one radio round trip.
- **Forwards the rest** (sends, repeater logins, telemetry requests, radio
  settings) under the same lock RemoteTerm uses for its own commands, so app
  traffic never interleaves with a sync or a send in progress.
- **Keeps the web UI in sync**: messages sent from an app are stored, shown,
  ACK-tracked and retried exactly like messages typed in the browser; contacts
  and channels added in an app appear in RemoteTerm too.

Some things are deliberately not proxied: rebooting, factory reset and private
key import are refused, and private key export follows
`MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT`. Changing the radio's own settings
from an app (name, location, frequency, TX power, tuning, flood scope, path hash
mode, signing) is **off by default** and refused until you switch on "Allow
connected apps to change radio settings" in **Settings → Virtual Node**; it
applies to every connected app at once. Set
`MESHCORE_VIRTUAL_NODE_READ_ONLY=true` to turn connected apps into viewers that
can read but never transmit or change anything, whatever that switch says.

**Settings → Virtual Node** also shows whether the node is listening and on
which address, every app connected right now (with a Disconnect button), and
every app the node remembers with how far into the history it has caught up
(with a Forget button, which makes that app's next connection start at the
present).

> [!WARNING]
> The companion protocol has no authentication, and neither does the virtual
> node — anyone who can reach the port can use the radio. Keep it on a trusted
> network (it is off by default). Basic Auth protects the web app only.

## Where To Go Next

- Advanced setup, troubleshooting, HTTPS, systemd, remediation variables, and debug logging: [README_ADVANCED.md](README_ADVANCED.md)
- Home Assistant-specific guidance and entity/sensor naming schemes: [README_HA.md](README_HA.md)
- Contributing, tests, linting, E2E notes, and important AGENTS files: [CONTRIBUTING.md](CONTRIBUTING.md)
- Live API docs after the backend is running: http://localhost:8000/docs

## Disclaimer

This is developed with very heavy agentic assistance -- there is no warranty of fitness for any purpose. It's been lovingly guided by an engineer with a passion for clean code and good tests, but it's still mostly LLM output, so you may find some bugs.

If extending, have your LLM read the three `AGENTS.md` files: `./AGENTS.md`, `./frontend/AGENTS.md`, and `./app/AGENTS.md`.
