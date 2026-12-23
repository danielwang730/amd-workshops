"""Generate the demo's sample photos: package labels, barcode close-ups, a fridge note, a receipt.

Everything is synthetic (fictional brands, valid EAN-13 barcodes from pantry_raid/catalog.json),
so the images are safe to show on a booth screen and the barcodes really scan.

    pip install pillow python-barcode zxing-cpp
    python scripts/make_samples.py
"""

from __future__ import annotations

import io
import json
import random
import textwrap
from pathlib import Path

import barcode
from barcode.writer import ImageWriter
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "samples"
CATALOG = json.loads((ROOT / "pantry_raid" / "catalog.json").read_text())["products"]
BY_SKU = {p["sku"]: p for p in CATALOG}

random.seed(7)

FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/mnt/c/Windows/Fonts")]


def font(names: list[str], size: int) -> ImageFont.FreeTypeFont:
    for name in names:
        for d in FONT_DIRS:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size)


SANS = ["bahnschrift.ttf", "DejaVuSans.ttf"]
SANS_BOLD = ["arialbd.ttf", "DejaVuSans-Bold.ttf"]
DISPLAY = ["impact.ttf", "DejaVuSans-Bold.ttf"]
HAND = ["Inkfree.ttf", "segoepr.ttf", "DejaVuSans.ttf"]
MONO = ["DejaVuSansMono.ttf"]


def ean_image(code: str, module_height: float = 18.0) -> Image.Image:
    buf = io.BytesIO()
    barcode.EAN13(code[:12], writer=ImageWriter()).write(
        buf, options={"module_height": module_height, "font_size": 9, "quiet_zone": 4, "text_distance": 4}
    )
    return Image.open(buf).convert("RGB")


def photo_finish(img: Image.Image, bg=(196, 164, 132), angle: float | None = None, pad: int = 60) -> Image.Image:
    """Make a flat render look a bit like a phone photo: tabletop, shadow, tilt, soft blur."""
    angle = random.uniform(-4, 4) if angle is None else angle
    w, h = img.size
    canvas = Image.new("RGB", (w + 2 * pad, h + 2 * pad), bg)
    shadow = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(shadow).rectangle([pad + 10, pad + 14, pad + w + 10, pad + h + 14], fill=110)
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas.paste((60, 45, 35), mask=shadow)
    canvas.paste(img, (pad, pad))
    canvas = canvas.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=bg)
    # warm light falloff
    vignette = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(vignette).ellipse([-w * 0.2, -h * 0.2, w * 1.2 + 2 * pad, h * 1.2 + 2 * pad], fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(80))
    dark = Image.new("RGB", canvas.size, (40, 30, 20))
    canvas = Image.composite(canvas, dark, vignette.point(lambda v: 150 + v * 105 // 255))
    return canvas.filter(ImageFilter.GaussianBlur(0.6))


def draw_wrapped_with_bold(draw, xy, text, width_px, regular, bold, bold_words, fill=(30, 30, 30), leading=1.35):
    """Ingredient-panel style text: allergen words in bold, like real EU/UK labels."""
    x0, y = xy
    x = x0
    line_h = int(regular.size * leading)
    for word in text.split(" "):
        clean = word.strip(",.():%0123456789").lower()
        f = bold if any(b in clean for b in bold_words) and clean else regular
        token = word + " "
        tw = draw.textlength(token, font=f)
        if x + tw > x0 + width_px:
            x, y = x0, y + line_h
        draw.text((x, y), token, font=f, fill=fill)
        x += tw
    return y + line_h


ALLERGEN_WORDS = ["milk", "hazelnut", "soy", "peanut", "wheat", "sesame", "oats", "almond", "egg", "fish", "tuna"]


def back_of_pack(sku: str, color: tuple[int, int, int], fname: str) -> None:
    p = BY_SKU[sku]
    W, H = 900, 1120
    img = Image.new("RGB", (W, H), (250, 247, 240))
    d = ImageDraw.Draw(img)

    d.rectangle([0, 0, W, 190], fill=color)
    d.text((40, 28), p["brand"].upper(), font=font(DISPLAY, 70), fill="white")
    d.text((42, 118), p["name"], font=font(SANS_BOLD, 38), fill="white")
    d.text((W - 40, 140), p["quantity"], font=font(SANS_BOLD, 32), fill="white", anchor="ra")

    y = 230
    d.text((40, y), "INGREDIENTS", font=font(SANS_BOLD, 30), fill=color)
    y = draw_wrapped_with_bold(
        d, (40, y + 48), p["ingredients"], W - 80, font(SANS, 27), font(SANS_BOLD, 27), ALLERGEN_WORDS
    )
    if p["may_contain"]:
        d.text((40, y + 6), "May contain: " + ", ".join(p["may_contain"]) + ".", font=font(SANS, 25), fill=(90, 90, 90))
        y += 40

    # Nutrition table
    y += 40
    d.rectangle([40, y, 520, y + 400], outline=(20, 20, 20), width=3)
    d.text((56, y + 12), "Nutrition", font=font(SANS_BOLD, 34), fill=(20, 20, 20))
    d.text((56, y + 56), "Typical values per 100 g", font=font(SANS, 22), fill=(60, 60, 60))
    rows = [
        ("Energy", f'{p["nutrition_per_100g"]["kcal"]} kcal'),
        ("Fat", f'{p["nutrition_per_100g"]["fat_g"]} g'),
        ("  of which saturates", f'{p["nutrition_per_100g"]["sat_fat_g"]} g'),
        ("Carbohydrate", f'{p["nutrition_per_100g"]["carbs_g"]} g'),
        ("  of which sugars", f'{p["nutrition_per_100g"]["sugars_g"]} g'),
        ("Protein", f'{p["nutrition_per_100g"]["protein_g"]} g'),
        ("Salt", f'{p["nutrition_per_100g"]["salt_g"]} g'),
    ]
    ry = y + 96
    for label, val in rows:
        d.line([56, ry - 6, 504, ry - 6], fill=(150, 150, 150), width=1)
        d.text((60, ry), label, font=font(SANS, 25), fill=(20, 20, 20))
        d.text((500, ry), val, font=font(SANS_BOLD, 25), fill=(20, 20, 20), anchor="ra")
        ry += 42

    # Nutri-Score badge + labels
    grade_colors = {"A": (3, 129, 65), "B": (133, 187, 47), "C": (254, 203, 2), "D": (238, 129, 0), "E": (230, 62, 17)}
    gx, gy = 560, y + 10
    d.rounded_rectangle([gx, gy, gx + 300, gy + 120], 24, fill=(240, 240, 240), outline=(120, 120, 120), width=2)
    d.text((gx + 20, gy + 12), "NUTRI-SCORE", font=font(SANS_BOLD, 22), fill=(60, 60, 60))
    for i, g in enumerate("ABCDE"):
        big = g == p["nutri_score"]
        bx = gx + 20 + i * 54
        d.rounded_rectangle([bx, gy + 48 - (8 if big else 0), bx + 50, gy + 104 + (8 if big else 0)], 10, fill=grade_colors[g])
        d.text((bx + 25, gy + 76), g, font=font(SANS_BOLD, 34 if big else 24), fill="white", anchor="mm")
    ly = gy + 150
    for lab in p["labels"]:
        d.rounded_rectangle([gx, ly, gx + 300, ly + 46], 23, outline=(40, 130, 60), width=3)
        d.text((gx + 150, ly + 23), lab.upper(), font=font(SANS_BOLD, 22), fill=(40, 130, 60), anchor="mm")
        ly += 58

    bc = ean_image(p["barcode"])
    bc.thumbnail((320, 190))
    img.paste(bc, (W - bc.width - 40, H - bc.height - 30))
    d.text((40, H - 70), f"Best before: see lid   •   Store in a cool, dry place", font=font(SANS, 22), fill=(110, 110, 110))

    photo_finish(img).save(OUT / fname)


def barcode_closeup(sku: str, pack_color: tuple[int, int, int], fname: str) -> None:
    """The 'I just pointed my phone at the barcode' shot."""
    p = BY_SKU[sku]
    W, H = 720, 520
    img = Image.new("RGB", (W, H), pack_color)
    d = ImageDraw.Draw(img)
    d.text((30, 24), p["brand"].upper(), font=font(DISPLAY, 54), fill="white")
    d.text((32, 92), p["name"], font=font(SANS_BOLD, 28), fill="white")
    sticker = ean_image(p["barcode"], module_height=22)
    sticker.thumbnail((440, 300))
    frame = Image.new("RGB", (sticker.width + 40, sticker.height + 40), "white")
    frame.paste(sticker, (20, 20))
    img.paste(frame, ((W - frame.width) // 2, H - frame.height - 40))
    photo_finish(img, bg=(210, 210, 205), angle=random.uniform(-7, 7), pad=40).save(OUT / fname)


def mystery_jar(fname: str) -> None:
    """Homemade jar, no barcode: the agent has to *read* it."""
    W, H = 760, 620
    img = Image.new("RGB", (W, H), (94, 140, 60))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([60, 60, W - 60, H - 60], 40, fill=(250, 243, 222), outline=(120, 90, 50), width=5)
    d.text((W // 2, 140), "Grandma's Pesto", font=font(HAND, 64), fill=(50, 90, 30), anchor="mm")
    d.text((W // 2, 205), "made with love - keep in fridge!", font=font(HAND, 30), fill=(120, 90, 50), anchor="mm")
    lines = textwrap.wrap(
        "fresh basil, extra virgin olive oil, parmesan (milk), pine nuts, garlic, lemon juice, sea salt, black pepper",
        34,
    )
    y = 270
    for line in lines:
        d.text((W // 2, y), line, font=font(HAND, 34), fill=(40, 40, 40), anchor="mm")
        y += 52
    d.text((W // 2, H - 110), "Jar #3  -  Aug batch", font=font(HAND, 28), fill=(120, 90, 50), anchor="mm")
    photo_finish(img, bg=(180, 200, 210)).save(OUT / fname)


def fridge_note(fname: str) -> None:
    W, H = 640, 720
    img = Image.new("RGB", (W, H), (255, 236, 120))
    d = ImageDraw.Draw(img)
    hand = font(HAND, 40)
    d.text((40, 40), "What's in the fridge:", font=font(HAND, 46), fill=(30, 40, 120))
    items = [
        "- 2 avocados (ripe!)",
        "- half a lemon",
        "- bunch of cilantro",
        "- feta, most of a block",
        "- leftover rice",
        "- 3 tomatoes",
        "- spinach - USE SOON",
        "- 1 red onion",
    ]
    y = 130
    for it in items:
        d.text((52 + random.randint(-4, 4), y), it, font=hand, fill=(30, 40, 120))
        y += 66
    d.text((W - 60, H - 70), "- Sam", font=font(HAND, 36), fill=(30, 40, 120), anchor="ra")
    photo_finish(img, bg=(235, 235, 238), angle=random.uniform(-5, 5)).save(OUT / fname)


def receipt(fname: str) -> None:
    W, H = 520, 980
    img = Image.new("RGB", (W, H), (252, 252, 250))
    d = ImageDraw.Draw(img)
    m, mb = font(MONO, 24), font(["DejaVuSansMono-Bold.ttf"], 28)
    d.text((W // 2, 40), "FRESH MART #042", font=mb, fill="black", anchor="mm")
    d.text((W // 2, 76), "123 Market St - Austin TX", font=m, fill="black", anchor="mm")
    lines = [
        ("CHICKPEAS 15OZ", "1.29"),
        ("COCONUT MILK", "2.49"),
        ("RED CURRY PASTE", "3.99"),
        ("JASMINE RICE 2LB", "4.79"),
        ("LIMES 3 @ 0.40", "1.20"),
        ("FRESH GINGER", "1.12"),
        ("SWEET POTATO 1.6LB", "2.38"),
        ("BABY SPINACH", "3.49"),
        ("SHRIMP RAW 1LB", "9.99"),
        ("GREEK YOGURT", "4.29"),
    ]
    y = 140
    for name, price in lines:
        d.text((30, y), name, font=m, fill="black")
        d.text((W - 30, y), price, font=m, fill="black", anchor="ra")
        y += 44
    d.line([30, y + 6, W - 30, y + 6], fill="black", width=2)
    total = sum(float(p) for _, p in lines)
    d.text((30, y + 24), "TOTAL", font=mb, fill="black")
    d.text((W - 30, y + 24), f"{total:.2f}", font=mb, fill="black", anchor="ra")
    d.text((W // 2, y + 110), "THANK YOU - COME AGAIN", font=m, fill="black", anchor="mm")
    photo_finish(img, bg=(70, 70, 75), angle=random.uniform(-3, 3)).save(OUT / fname)


def contact_sheet(fnames: list[str], out: str) -> None:
    thumbs = []
    for f in fnames:
        im = Image.open(OUT / f)
        im.thumbnail((360, 360))
        tile = Image.new("RGB", (380, 420), "white")
        tile.paste(im, ((380 - im.width) // 2, 10))
        ImageDraw.Draw(tile).text((190, 395), f, font=font(SANS, 18), fill=(60, 60, 60), anchor="mm")
        thumbs.append(tile)
    cols = 4
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 380, rows * 420), "white")
    for i, t in enumerate(thumbs):
        sheet.paste(t, ((i % cols) * 380, (i // cols) * 420))
    sheet.save(ROOT / "assets" / out)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    back_of_pack("thai-noodle-kit", (200, 40, 40), "pack_thai_noodle.png")
    back_of_pack("cocoa-cloud", (92, 52, 30), "pack_cocoa_cloud.png")
    back_of_pack("granola", (214, 140, 20), "pack_granola.png")
    barcode_closeup("oat-drink", (70, 130, 190), "barcode_oat_drink.png")
    barcode_closeup("black-beans", (40, 40, 40), "barcode_black_beans.png")
    barcode_closeup("tuna", (20, 90, 140), "barcode_tuna.png")
    barcode_closeup("penne", (30, 70, 150), "barcode_penne.png")
    barcode_closeup("eggs", (230, 170, 60), "barcode_eggs.png")
    mystery_jar("jar_grandmas_pesto.png")
    fridge_note("fridge_note.png")
    receipt("receipt.png")
    files = sorted(p.name for p in OUT.glob("*.png"))
    contact_sheet(files, "sample_contact_sheet.png")
    print("wrote", len(files), "samples to", OUT)
