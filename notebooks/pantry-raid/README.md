# 🥫 Pantry Raid: Snap it. Scan it. Cook it.

**A booth or stage demo, not a workshop.** It shows a multimodal, multi-agent cooking assistant running entirely on open models, on one AMD Instinct MI300X.

Visitors drop in photos of food (barcodes, the back of a package, a handwritten fridge note, a receipt), tick their dietary restrictions, and a brigade of AI agents reads the labels, flags allergens, and comes back with recipes that are actually safe for them.

![architecture](assets/architecture.png)

## The pitch in one breath

> Two frontier-class open models (Gemma 4 31B + Gemma 4 26B-A4B), in full BF16, on **one** GPU, served by vLLM on ROCm, driving an open-source agent (Hermes) that fans out to three parallel sub-agents. No API keys, no rate limits, nothing leaves the box.

## What's in here

| Path | What it is |
|---|---|
| `pantry_raid_demo.ipynb` | The presenter notebook: six short "courses" from ROCm to the live app |
| `pantry_raid/tools.py` | Barcode scanner (zxing-cpp) + product lookup (demo catalog → Open Food Facts). Also a CLI the agent calls |
| `pantry_raid/catalog.json` | 8 fictional products with real, scannable EAN-13 barcodes (`2xx` in-store prefix, so they never collide with real products) |
| `pantry_raid/app.py` | Gradio web app: photo drop / webcam, diet picker, modes, engine switch, live GPU stats |
| `hermes/config.yaml` | Hermes config: main agent → `:8000` (31B), sub-agents → `:8001` (26B-A4B), vision → `:8000` |
| `hermes/SOUL.md` | Chef Pepper's personality and safety rules |
| `hermes/skills/pantry-raid/SKILL.md` | The brigade protocol: scan → read → delegate (3 in parallel) → judge |
| `hermes/env.example` | Turns on the Hermes OpenAI-compatible API server (`:8642`) |
| `assets/samples/` | 11 synthetic photos (packages, barcodes, a pesto jar, fridge note, receipt) |
| `scripts/make_samples.py` | Regenerates the sample photos |

![samples](assets/sample_contact_sheet.png)

## The app

![app](assets/app_preview.png)

Four one-click scenarios are built in, each with a "gotcha" the Diet Guardian should catch:

| Scenario | The gotcha |
|---|---|
| 🥜 The peanut trap | Two peanut products, plus a fridge note with no barcode that has to be *read* |
| 🌱 Vegan date night | "Vegetarian" ≠ vegan (milk powder, parmesan); penne "may contain eggs" |
| 📦 Mystery box | Must use 3+ items; the receipt is read line by line |
| 🌾 Celiac snack attack | Oats: not wheat, but usually cross-contaminated |

Plus **📱 Bring your own**: scan a real snack from the booth table and it's looked up live in Open Food Facts.

## Run of show

**5-minute booth loop:** (models pre-warmed) open the app → "peanut trap" scenario → point at the Guardian's AVOID calls and the disqualified recipe → let a visitor scan a real snack → flip to the notebook's Rush Hour cell (64 diners at once) for the "one GPU" punchline.

**15-minute stage version:** walk the notebook top to bottom. Courses 1–2 are pre-run; re-run the `amd-smi` cells live. Do the Rush Hour cell live. In Course 5, switch to the **Hermes terminal** (chat on the left, `amd-smi` on the right) and run the five-beat script: say hi → teach it Mia's peanut allergy → `/new now` → the peanut trap (it remembers the allergy without being told, and the GPU spikes when three sub-agents start) → the granola follow-up. Finish in the app with a volunteer's dietary restriction.

**Between visitors:** run the "🧽 Between visitors" cell to wipe Hermes' memory (it keeps a backup).

## Optional: Open WebUI in front of Hermes

If you want a browser chat window for Chef Pepper (instead of, or alongside, the terminal), Open WebUI can point at the Hermes API server. Run it on the droplet host once the Hermes gateway is up:

```bash
docker run -d --name open-webui --network=host \
  -e PORT=3000 \
  -e OPENAI_API_BASE_URL=http://localhost:8642/v1 \
  -e OPENAI_API_KEY=pantry-raid \
  -e ENABLE_OLLAMA_API=false \
  -e WEBUI_AUTH=False \
  -v open-webui:/app/backend/data \
  ghcr.io/open-webui/open-webui:main
```

Then open `http://<droplet-ip>:3000` and pick the `hermes-agent` model. Two caveats: the env vars only apply on its first launch (after that, settings live in the `open-webui` volume), and photos uploaded there arrive as inline images rather than file paths, which the `pantry-raid` skill isn't built around. For photos, use the Pantry Raid app or the terminal.

## Setup (MI300X droplet)

```bash
docker run -d --name pantry-raid \
  --device=/dev/kfd --device=/dev/dri --group-add video \
  --ipc=host --network=host --shm-size 32G \
  --cap-add=SYS_PTRACE --security-opt seccomp=unconfined \
  -v ~/.cache/huggingface:/root/.cache/huggingface \
  -v $PWD/pantry-raid:/workspace/pantry-raid -w /workspace/pantry-raid \
  --entrypoint bash vllm/vllm-openai-rocm:latest \
  -c "pip install -q -r requirements.txt && \
      jupyter lab --allow-root --ip=0.0.0.0 --port=8888 --no-browser --IdentityProvider.token=''"
```

Then open `http://<droplet-ip>:8888/lab` and run the notebook. The app is at `http://<droplet-ip>:7860`.

Memory budget on the 192 GB card: 31B at `0.50` (~62 GB weights + KV cache) + 26B-A4B at `0.38` (~52 GB weights + KV cache), leaving headroom for the notebook kernel.

## Status: what's verified and what isn't

This is a **draft**. Nothing has run on a GPU yet.

**Tested locally (no GPU):**
- All 8 sample barcodes decode through the "phone photo" effects (tilt, blur, vignette), and the 3 no-barcode images correctly fall through to vision.
- The Gradio app builds and renders on Gradio 6, scenarios load, the scanner cards render, and it degrades gracefully when no model is up.
- Notebook is valid nbformat; Python cells parse.

**Needs verifying on the droplet before showing anyone:**
- [ ] Both Gemma 4 servers coexisting at `0.50` / `0.38` utilization (and actual `amd-smi` output fields in the app's GPU line).
- [ ] Hermes config keys against the installed version (`toolsets`, `delegation.oneshot_max_children`, `auxiliary.vision.*`), and whether `install.sh` runs cleanly non-interactively from a notebook cell.
- [ ] `hermes gateway` command name and that the API server streams the brigade's final answer (and how it surfaces tool progress).
- [ ] `vision_analyze` on a custom endpoint going through `auxiliary.vision` to Gemma 4 31B.
- [ ] Whether `delegate_task` in API-server mode waits for all three children before answering.
- [ ] Rush Hour numbers, to pick the right `DINERS` count for a good punchline.
- [ ] The terminal chat: whether plain `hermes` or `hermes --tui` looks better on a booth screen, that `/new now` skips the confirmation, and that the allergy lands in `~/.hermes/memories/` and is recalled in the next session.
- [ ] That blanking the memory files (the "Between visitors" cell) is a clean reset as far as Hermes is concerned.
- [ ] Open WebUI (optional): that it lists `hermes-agent` and streams replies from the gateway.

## Ideas parked for later

- A "kitchen ticket rail" panel in the app showing each sub-agent's status live (needs Hermes run events, not just the final stream).
- Voice input: Gemma 4 takes audio, so "what can I make with this?" could be spoken.
- A printer at the booth that prints the Chef's Pick as a recipe card.
