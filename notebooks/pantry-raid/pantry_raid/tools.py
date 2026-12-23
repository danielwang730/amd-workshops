"""Pantry Raid tools: find barcodes in a photo, then look up what's inside the package.

Lookup order:
  1. The local demo catalog (fictional products, works with no network).
  2. Open Food Facts (open data, ~4M real products) for anything else.

Run as a script to get JSON for one or more images (this is what the Hermes skill calls):
    python -m pantry_raid.tools assets/samples/pack_thai_noodle.png assets/samples/fridge_note.png
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

import requests
import zxingcpp
from PIL import Image, ImageOps

CATALOG_PATH = Path(__file__).with_name("catalog.json")
OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
OFF_FIELDS = (
    "product_name,brands,quantity,ingredients_text_en,ingredients_text,"
    "allergens_tags,traces_tags,labels_tags,nutriscore_grade,nutriments"
)
USER_AGENT = "PantryRaidDemo/0.1 (AMD Instinct demo)"


@lru_cache(maxsize=1)
def _catalog() -> dict[str, dict]:
    products = json.loads(CATALOG_PATH.read_text())["products"]
    return {p["barcode"]: p for p in products}


def decode_barcodes(image_path: str | Path) -> list[dict]:
    """Return every 1D/2D code zxing-cpp can find in the image."""
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    return [
        {"code": r.text, "format": str(r.format).split(".")[-1]}
        for r in zxingcpp.read_barcodes(img)
        if r.valid
    ]


def _tags(tags: list[str] | None) -> list[str]:
    # Open Food Facts tags look like "en:peanuts" -> "peanuts"
    return [t.split(":", 1)[-1].replace("-", " ") for t in (tags or [])]


def _from_open_food_facts(code: str) -> dict | None:
    try:
        resp = requests.get(
            OFF_URL.format(code=code),
            params={"fields": OFF_FIELDS},
            headers={"User-Agent": USER_AGENT},
            timeout=8,
        )
        data = resp.json()
    except (requests.RequestException, ValueError):
        return None
    if data.get("status") != 1:
        return None
    p = data["product"]
    n = p.get("nutriments", {})
    return {
        "barcode": code,
        "name": p.get("product_name") or "Unknown product",
        "brand": p.get("brands", ""),
        "quantity": p.get("quantity", ""),
        "ingredients": p.get("ingredients_text_en") or p.get("ingredients_text", ""),
        "allergens": _tags(p.get("allergens_tags")),
        "may_contain": _tags(p.get("traces_tags")),
        "labels": _tags(p.get("labels_tags")),
        "nutrition_per_100g": {
            "kcal": n.get("energy-kcal_100g"),
            "fat_g": n.get("fat_100g"),
            "sat_fat_g": n.get("saturated-fat_100g"),
            "carbs_g": n.get("carbohydrates_100g"),
            "sugars_g": n.get("sugars_100g"),
            "protein_g": n.get("proteins_100g"),
            "salt_g": n.get("salt_100g"),
        },
        "nutri_score": (p.get("nutriscore_grade") or "?").upper(),
    }


def lookup_product(code: str) -> dict | None:
    """Barcode -> product facts, or None if nobody has heard of it."""
    if code in _catalog():
        return {**_catalog()[code], "source": "demo catalog"}
    product = _from_open_food_facts(code)
    if product:
        product["source"] = "Open Food Facts"
    return product


def scan_image(image_path: str | Path) -> dict:
    """Everything the agents need to know about one photo, as plain JSON."""
    codes = decode_barcodes(image_path)
    result = {"image": str(image_path), "barcodes": codes, "products": []}
    for c in codes:
        product = lookup_product(c["code"])
        if product:
            result["products"].append(product)
    if not codes:
        result["next_step"] = (
            "No barcode found. Look at the image with vision to read the label, "
            "note, or receipt directly."
        )
    elif not result["products"]:
        result["next_step"] = "Barcode found but unknown product. Read the label with vision."
    return result


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit("usage: python -m pantry_raid.tools IMAGE [IMAGE ...]")
    print(json.dumps([scan_image(p) for p in argv], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
