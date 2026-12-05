# KiryanaOS — HackShpere Round 2

Local-first smart kiryana / wholesale operations. React + Vite, FastAPI, offline SQLite, Faster-Whisper Small INT8 (CPU), Groq text/speech fallback and NVIDIA hosted image transcription. One shop, multiple customers, web chat, and an optional local Baileys connection for WhatsApp. The original approved `plan.md` and ten supplied UI references are included under `docs/`.

**Status:** Working source implementation with tested deterministic backend workflows. This is a hackathon prototype, not a verified production deployment. Read `docs/IMPLEMENTATION_STATUS.md` for test coverage, deviations and remaining verification. No live model credentials or model weights are included.

## Windows setup (16 GB RAM, no GPU)

Install Python 3.10 or newer (64-bit), Node.js 22 or newer, and Git. The setup script installs the Python and Node.js dependencies and builds the frontend. It uses the browser configured in `CHROMIUM_PATH` when present. Otherwise it installs Playwright Chromium for invoice rendering.

1. Extract this ZIP to a normal writable folder, e.g. `C:\Projects\KiryanaOS`. Open PowerShell in the extracted `KiryanaOS` folder.
2. Run the following (allow local scripts only for this process):

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
```

3. Open `.env` in a text editor (setup copied `.env.example`). Change `OWNER_PASSWORD` to a strong password and enter your API keys. Keep `.env` out of Git. The initial model candidates are configurable; use the exact IDs exposed by your accounts:

```dotenv
GROQ_API_KEY=your_groq_key
GROQ_TEXT_MODEL=openai/gpt-oss-20b
GROQ_TEXT_FALLBACK_MODEL=openai/gpt-oss-120b
GROQ_STT_MODEL=whisper-large-v3
NVIDIA_API_KEY=your_nvidia_key
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
NVIDIA_VISION_MODEL=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
OWNER_USERNAME=owner
OWNER_PASSWORD=choose-a-strong-local-password
DEMO_MODE=true
PRELOAD_STT=true
```

Defaults are candidates, not promises of API access or Urdu accuracy. NVIDIA adapter expects an OpenAI-compatible chat completions **vision** endpoint, not an arbitrary dedicated `/ocr` CV endpoint. The provider receives uploaded photos only when using its OCR/vision adapter. Groq receives selected context and customer messages only when code-first processing falls back. Groq speech receives audio when local inference fails. Use synthetic/consented data for demo.

4. Prepare the local model and seed the example practice records (optional; do not seed if using your own data). With `LOCAL_STT_MODEL=small`, the app first checks the project folder and its two parent folders for the downloaded model files. For another download location, set `LOCAL_STT_MODEL` to the full folder path in `.env`.

```powershell
.\scripts\download-model.ps1
.\scripts\seed.ps1
.\scripts\start.ps1 -WithWhatsApp
```

5. Open **http://127.0.0.1:8000** in Chrome/Edge. Sign in with the owner credentials in `.env`. Open the browser customer chat via the top-right link in a separate tab, or use an incognito window and select Customer chat. Sample customer phone: `03005550192`. Phone-only identification is **demo mode**. Real WhatsApp messages use the separately paired shop phone.

The practice catalog/history is loaded from files in `seed/`; the app does not contain hardcoded test-specific bills or customer replies. To start with empty data, skip the seed command. Import catalog, customer, stock and history records on the Inventory page.

### Manual development mode

```powershell
# Terminal 1 (from project root)
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Terminal 2 (from project root)
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to port 8000. Interactive API documentation: `http://127.0.0.1:8000/docs`. Run a single backend worker (local model and per-customer locks). Do not expose this demo server to the public Internet or use real personal/credit records with demo phone sign-in.

### Run the WhatsApp bridge

When you use `.\scripts\start.ps1 -WithWhatsApp`, the Node.js bridge starts with the app. Its console output goes to `data/whatsapp/bridge.stdout.log` and `data/whatsapp/bridge.stderr.log`. For frontend development with separate terminals, start the bridge in a third PowerShell window at the project root.

```powershell
cd whatsapp
npm.cmd ci
npm.cmd start
```

Open **WhatsApp** in the owner dashboard and select **Connect WhatsApp**. On the shop phone, open WhatsApp, choose **Linked devices**, and scan the QR code. The local service stores its linked-device session under `data/whatsapp/` and reconnects when restarted. Keep this directory private. The bridge listens on loopback port 3010 and contacts FastAPI on port 8000. If you change those ports, set `WHATSAPP_BRIDGE_PORT` and `WHATSAPP_BACKEND_PORT` in the project `.env`.

Paste Pakistani mobile numbers or upload a CSV or Excel file with a `phone` column (up to 250 unique recipients per batch). Enter a message, confirm recipient consent if it is not already recorded, review the preview, then select **Start batch**. KiryanaOS removes duplicates and checks each eligible number before it sends. The batch shows skipped recipients and delivery updates. A lookup failure can be retried automatically. If the outcome of a send is unclear, the batch flags it for review. Recipients can reply `STOP` to opt out of list messages or `START` to opt in. Regular order conversations use the existing KiryanaOS inbox and order rules.

Baileys is an unofficial linked-device integration. Use a dedicated test account for the hackathon walkthrough. Dashboard delivery status starts updating after pairing and a live test message.

## Model verification and benchmarking

- Local speech: multilingual `small`, CPU, INT8, 4 threads, 1 worker, beam 5, VAD. Model download around 486 MB plus dependencies. No local OCR/LLM/embedding weights. Install `requirements-voice.txt` to enable Faster-Whisper and PyAV.
- Groq: current text IDs above replace deprecated Llama candidates; verify your account and structured output support. See https://console.groq.com/docs/models and https://console.groq.com/docs/deprecations .
- NVIDIA: configurable vision chat endpoint documented at https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference . Validate handwritten Urdu photos before judging.
- To run actual model tests on the target PC (no business records changed), from project root:

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.verify_models --audio "C:\practice\voice.ogg" --image "C:\practice\list.jpg"
```

Use real practice samples, test with network disconnected, compare ground truth product/quantity/unit, and record median/P95 latency. Do not use a mocked test as proof of real OCR accuracy. Missing usage is shown as unavailable. The UI does not fabricate API cost.

## Demo flow

1. Owner loads catalog and customer/history JSON, CSV or Excel using preview/apply.
2. Customer sends text or records/uploads a voice note or photo. Chat asks one pending question at a time. For seed practice, send `2 kg chawal, dedh dozen anday, aur wohi doodh jo pichli baar liya tha`, select correct rice, confirm history and alternative, choose cash/credit, accept quote.
3. Owner sees confirmed order; download English or Urdu PDF and exports. Customer edits with `Make the rice 5 kg and remove the eggs`, accepts new quote. Order revision shows V1/V2 and inventory deltas.
4. Owner marks packed; customer requests `Deliver tomorrow instead`. Owner approves/rejects the locked edit; approved change requires customer acceptance.
5. Test a 500 kg household quantity, duplicate within 120 seconds, new number credit, complaint, invalid units and price changes. Inspect actual traces.

## Data imports

Inventory → Import data supports CSV (UTF-8), XLSX first sheet, JSON arrays or `{"records":[...]}`. Optional JSON column mapping such as `{"Product":"name","Rate":"price"}`. Required data examples live in `seed/`. Catalog price and credit values are rupees; quantity is in the product's sale unit. `stock` import is absolute available stock, not a delta. Imported history does not deduct stock or create sales; opening credit is applied only for newly imported customers. Owner must provide the category for substitution and accurate aliases for matching. Update daily prices using catalog editor. Validate imports against existing stock/reservations before use.

## Tests and persistence

```powershell
.\scripts\test.ps1
```

Tests use temporary separate SQLite databases. They explicitly mock a provider transport in one adapter test; no real model calls are made. For PDFs, the included test currently uses system Chromium when found; the normal app uses Playwright-installed Chromium (or `CHROMIUM_PATH`). Install an Urdu-capable font on Windows if Urdu glyphs render incorrectly; no fonts are distributed with this project.

Runtime files are in `data/`: `kiryana.db`, protected uploaded media, cached invoice PDFs and Whisper weights. Back up with SQLite backup API or shut down app before copying database (and any WAL files). Do not delete a live DB. Runtime data, keys, Node modules, virtual environment and model weights are excluded from the source ZIP. All financial values use integer paisa, quantities integer base units; order revisions commit deltas atomically. Current reports reflect actual stored data.

## Folder guide

- `backend/app/db.py`: persistent schema, transactions, auth-related primitives.
- `backend/app/catalog.py`: import validation, unit normalization and products.
- `backend/app/ai.py`: code-first parser, Groq model routing, local STT, NVIDIA vision, actual traces.
- `backend/app/engine.py`: matching, conversation state, stock, pricing, credit, approvals and edits.
- `backend/app/main.py`: API, auth, media, imports, dashboard, corrections and reports.
- `backend/app/reports.py`: CSV, invoice snapshots, Chromium PDF.
- `frontend/src/`: owner workspace, ten reference-inspired screens, customer chat, CSS.
- `backend/tests/`: functional and safety tests.
- `scripts/`: Windows setup/download/seed/start/test.
- `docs/`: original UI images and implementation verification notes.

See the original `plan.md` for the full architecture and scoring contract. See `docs/IMPLEMENTATION_STATUS.md` for remaining acceptance gates before submission. Do not commit after the organizer's freeze; run your own Git status/log and submit the verified hash.
