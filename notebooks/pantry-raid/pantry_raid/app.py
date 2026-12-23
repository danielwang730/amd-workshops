"""Pantry Raid web app: drop in food photos, pick a diet, let the brigade cook.

Two engines, same UI:
  • Hermes brigade: Chef Pepper (Gemma 4 31B) + parallel subagents (Gemma 4 26B-A4B) via the
    Hermes API server on :8642. This is the multi-agent path.
  • Solo Gemma: one multimodal call straight to vLLM on :8000. A useful baseline, and a
    fallback if you need one mid-demo.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import gradio as gr
from openai import OpenAI

from pantry_raid.tools import scan_image

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "inbox"
SAMPLES = ROOT / "assets" / "samples"

API_KEY = "pantry-raid"
HERMES = OpenAI(base_url="http://localhost:8642/v1", api_key=API_KEY)
GEMMA = OpenAI(base_url="http://localhost:8000/v1", api_key=API_KEY)
GEMMA_MODEL = "gemma-4-31b"

RESTRICTIONS = [
    "🌱 Vegan", "🥚 Vegetarian", "🥜 Peanut allergy", "🌰 Tree-nut allergy", "🌾 Gluten-free",
    "🥛 Dairy-free", "🐟 No fish or shellfish", "☪️ Halal", "🧂 Low sodium", "💪 High protein",
]
MODES = {
    "🍽️ Weeknight dinner": "weeknight",
    "📦 Mystery Box Challenge": "mystery-box",
    "🍿 Snack attack": "snack-attack",
    "🕯️ Impress a date": "date-night",
}
THEME = gr.themes.Soft(primary_hue="red")  # Gradio 6: pass to launch(theme=THEME)
ENGINES = ["🧑‍🍳 Hermes brigade (multi-agent)", "⚡ Solo Gemma (single call)"]

SOLO_SYSTEM = """You are Chef Pepper, an upbeat head chef. From the diner's photos and the scanner facts:
1. List what they have (table: item, source, allergens).
2. Rule each item SAFE / CAUTION / AVOID for this diner, quoting the triggering ingredient.
3. Suggest two recipes that use only SAFE items: name, ingredients, 5-7 steps, time.
4. End with a one-line "Chef's pick".
Food safety beats creativity. Never invent allergen facts; if unsure, rule CAUTION."""


def _save_uploads(files: list[str] | None, webcam: str | None) -> list[Path]:
    batch = INBOX / uuid.uuid4().hex[:8]
    batch.mkdir(parents=True, exist_ok=True)
    sources: list[str] = list(files or []) + ([webcam] if webcam else [])
    paths = []
    for i, src in enumerate(sources):
        dst = batch / f"{i:02d}_{Path(src).name}"
        shutil.copy(src, dst)
        paths.append(dst)
    return paths


def _profile(restrictions: list[str], notes: str, spice: int, mode_label: str) -> str:
    return "\n".join([
        f"- Restrictions: {', '.join(r.split(' ', 1)[1] for r in restrictions) or 'none'}",
        f"- Notes: {notes.strip() or 'none'}",
        f"- Spice tolerance: {spice}/5",
        f"- Mode: {MODES[mode_label]}",
    ])


def _scan_cards(scans: list[dict]) -> str:
    """Instant feedback: what the barcode scanner found before any LLM runs."""
    lines = ["### 🔎 Scanner (runs on CPU, instant)"]
    for s in scans:
        name = Path(s["image"]).name
        if s["products"]:
            for p in s["products"]:
                allergens = ", ".join(p["allergens"]) or "none listed"
                lines.append(f"- **{p['name']}** ({p['brand']}) · ⚠️ {allergens} · _{p['source']}_")
        else:
            lines.append(f"- `{name}`: no barcode, handing to Gemma's eyes 👀")
    return "\n".join(lines)


def _data_url(path: Path) -> str:
    return f"data:image/{path.suffix.lstrip('.') or 'png'};base64," + base64.b64encode(path.read_bytes()).decode()


def _stream_hermes(paths: list[Path], profile: str):
    prompt = (
        "Use the pantry-raid skill.\n\nPhotos:\n"
        + "\n".join(f"- {p}" for p in paths)
        + f"\n\nDiner profile:\n{profile}"
    )
    stream = HERMES.chat.completions.create(
        model="hermes-agent", stream=True, messages=[{"role": "user", "content": prompt}]
    )
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def _stream_solo(paths: list[Path], scans: list[dict], profile: str):
    content = [{"type": "text", "text": f"Diner profile:\n{profile}\n\nScanner facts:\n{json.dumps(scans)}"}]
    content += [{"type": "image_url", "image_url": {"url": _data_url(p)}} for p in paths]
    stream = GEMMA.chat.completions.create(
        model=GEMMA_MODEL,
        stream=True,
        messages=[{"role": "system", "content": SOLO_SYSTEM}, {"role": "user", "content": content}],
    )
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def gpu_snapshot() -> str:
    """One line of GPU telemetry from amd-smi (field names vary a bit across ROCm releases)."""
    try:
        raw = subprocess.run(
            ["amd-smi", "metric", "--usage", "--mem-usage", "--json"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        data = json.loads(raw)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "amd-smi not available"

    found: dict[str, Any] = {}

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in {"gfx_activity", "used_vram", "total_vram"}:
                    found.setdefault(k, v.get("value") if isinstance(v, dict) else v)
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    used, total = found.get("used_vram"), found.get("total_vram")
    mem = f"{float(used) / 1024:.0f} / {float(total) / 1024:.0f} GB VRAM" if used and total else "VRAM n/a"
    return f"🟥 MI300X · {found.get('gfx_activity', '?')}% busy · {mem}"


def raid(files, webcam, restrictions, notes, spice, mode_label, engine):
    if not files and not webcam:
        yield "📸 Drop in at least one photo (or pick a scenario below).", ""
        return

    paths = _save_uploads(files, webcam)
    scans = [scan_image(p) for p in paths]
    profile = _profile(restrictions or [], notes or "", spice, mode_label)
    header = _scan_cards(scans) + "\n\n---\n"
    yield header + "_🔥 The kitchen is heating up..._", gpu_snapshot()

    use_hermes = engine == ENGINES[0]
    tokens = _stream_hermes(paths, profile) if use_hermes else _stream_solo(paths, scans, profile)
    out, n, start = "", 0, time.time()
    try:
        for piece in tokens:
            out += piece
            n += 1
            if n % 8 == 0:
                rate = n / max(time.time() - start, 1e-6)
                yield header + out, f"{gpu_snapshot()} · ≈{rate:.0f} tok/s streamed"
    except Exception as e:  # keep the booth demo alive no matter what
        hint = "Try the ⚡ Solo Gemma engine." if use_hermes else "Is the vLLM server up?"
        out += f"\n\n> 🧯 Kitchen fire: `{e}`. {hint}"
    elapsed = time.time() - start
    yield header + out, f"{gpu_snapshot()} · done in {elapsed:.1f}s · ≈{n / max(elapsed, 1e-6):.0f} tok/s"


SCENARIOS = [
    # files, restrictions, notes, mode
    [[str(SAMPLES / f) for f in ("pack_thai_noodle.png", "pack_granola.png", "barcode_eggs.png", "fridge_note.png")],
     ["🥜 Peanut allergy"], "Cooking for my 7-year-old", "🍽️ Weeknight dinner"],
    [[str(SAMPLES / f) for f in ("pack_cocoa_cloud.png", "barcode_oat_drink.png", "barcode_black_beans.png", "barcode_penne.png", "jar_grandmas_pesto.png")],
     ["🌱 Vegan"], "Something that looks fancy", "🕯️ Impress a date"],
    [[str(SAMPLES / f) for f in ("barcode_tuna.png", "barcode_penne.png", "receipt.png", "jar_grandmas_pesto.png")],
     [], "Surprise me!", "📦 Mystery Box Challenge"],
    [[str(SAMPLES / f) for f in ("pack_granola.png", "barcode_oat_drink.png", "barcode_black_beans.png", "barcode_eggs.png")],
     ["🌾 Gluten-free"], "Celiac, so strict please", "🍿 Snack attack"],
]


def build_app() -> gr.Blocks:
    with gr.Blocks(title="Pantry Raid · AMD Instinct") as demo:
        gr.Markdown(
            "# 🥫 Pantry Raid\n"
            "**Snap it. Scan it. Cook it.** Open models (Gemma 4) and open agents (Hermes), "
            "served by vLLM on a single AMD Instinct MI300X."
        )
        with gr.Row():
            with gr.Column(scale=1):
                files = gr.File(label="📸 Drop food photos here", file_count="multiple", file_types=["image"], height=140)
                webcam = gr.Image(label="...or snap one", sources=["webcam"], type="filepath", height=200)
                restrictions = gr.CheckboxGroup(RESTRICTIONS, label="🛡️ Who's eating?")
                notes = gr.Textbox(label="Anything else?", placeholder="hates cilantro, cooking for 6, only has a microwave...")
                spice = gr.Slider(0, 5, value=2, step=1, label="🌶️ Spice tolerance")
                mode = gr.Radio(list(MODES), value="🍽️ Weeknight dinner", label="Mode")
                engine = gr.Radio(ENGINES, value=ENGINES[0], label="Kitchen")
                go = gr.Button("🔥 Raid my pantry!", variant="primary", size="lg")
            with gr.Column(scale=2):
                gr.Examples(
                    SCENARIOS,
                    inputs=[files, restrictions, notes, mode],
                    label="🎬 Try a scenario",
                    example_labels=["🥜 The peanut trap", "🌱 Vegan date night", "📦 Mystery box", "🌾 Celiac snack attack"],
                )
                preview = gr.Gallery(label="On the counter", columns=5, height=200, object_fit="contain")
                stats = gr.Markdown(gpu_snapshot())
                result = gr.Markdown("Your menu will appear here.")

        files.change(lambda fs: fs or [], files, preview)
        go.click(raid, [files, webcam, restrictions, notes, spice, mode, engine], [result, stats])
    return demo


if __name__ == "__main__":
    build_app().launch(server_name="0.0.0.0", server_port=7860, theme=THEME)
