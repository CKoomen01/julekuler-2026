#!/usr/bin/env python3
"""Julekuler 2026 – lager fotorealistiske bilder til nettsiden med Google Gemini.

Kjør én gang fra rotmappen:
    python kilde/scripts/lag_bilder.py                 # lager alle bildene
    python kilde/scripts/lag_bilder.py --bare tre,nisse  # lager bare noen på nytt
    python kilde/scripts/lag_bilder.py --modell gemini-2.5-flash-image

Nøkkelen hentes fra miljøvariabelen GEMINI_API_KEY (eller GOOGLE_API_KEY). Finnes den
ikke, spør skriptet etter den med skjult inntasting. Nøkkelen lagres aldri på disk.

Bildene lagres i bilder/ og listes i bilder/bilder.json, som byggeskriptet leser.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROT = Path(__file__).resolve().parents[2]
UT = ROT / "bilder"
API = "https://generativelanguage.googleapis.com/v1beta"

FELLES = ("Ultra-detailed, photorealistic, cinematic lighting, shot on a full-frame camera, "
          "high dynamic range. Absolutely no text, letters, logos or watermarks.")

BILDER = {
    "hero": ("16:9",
             "Wide cinematic night landscape of a snowy Norwegian spruce forest under vivid emerald-green and "
             "magenta aurora borealis, a deep navy sky full of stars, soft falling snow, a tiny cozy red wooden "
             "cabin with warm glowing windows far in the distance. The lower third of the image is calm, dark "
             "snowy ground so text can be placed on top. " + FELLES),
    "tre": ("9:16",
            "A single tall Norway spruce Christmas tree, perfectly symmetrical cone shape, centered in the frame. "
            "The very tip of the tree is at about 5% from the top of the image and the bottom branches end at about "
            "92% from the top; the widest part is about 80% of the image width. Lush dark-green needles lit only by "
            "hundreds of tiny warm-white fairy lights. NO ornaments, NO baubles, NO star, NO tree stand visible. "
            "Isolated on a pure black background, studio photography. " + FELLES),
    "slede": ("16:9",
              "Santa Claus in his wooden sleigh pulled by eight reindeer, flying from left to right across the "
              "night sky, side view, the reindeer in front galloping in the air, warm golden rim light outlining "
              "the silhouettes, small magical sparkle trail behind the sleigh. Pure black background, nothing else "
              "in the frame. " + FELLES),
    "reinsdyr": ("16:9",
                 "A majestic Scandinavian reindeer with large velvet antlers standing in deep snow at night in "
                 "Norwegian Lapland, frost on its fur, breath visible in the cold air, green aurora borealis in "
                 "the sky behind, shallow depth of field, National Geographic wildlife photography. The reindeer "
                 "stands on the right third of the frame. " + FELLES),
    "nisse": ("1:1",
              "A jolly, friendly Santa Claus with a full white beard, round glasses and his red suit, sitting in a "
              "cozy wooden cabin at night in front of several glowing computer monitors showing green and red "
              "stock market candlestick charts, smiling and pointing at a screen, warm fireplace light mixed with "
              "cool blue screen glow, a cup of cocoa on the desk, shallow depth of field. Screens show only "
              "abstract charts, no readable text. " + FELLES),
}

FORETRUKNE = ["pro-image", "flash-image", "imagen-4.0-ultra", "imagen-4.0-generate", "imagen-4", "imagen", "image"]


def kall(url: str, nokkel: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"x-goog-api-key": nokkel, "Content-Type": "application/json"},
                                 method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        tekst = e.read().decode("utf-8", "replace")
        try:
            tekst = json.loads(tekst)["error"]["message"]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code}: {tekst[:300]}") from None


def finn_modeller(nokkel: str) -> list[tuple[str, str]]:
    """Returnerer [(modellnavn, metode)] sortert etter hvor godt de egner seg."""
    modeller, side = [], ""
    while True:
        svar = kall(f"{API}/models?pageSize=200" + (f"&pageToken={side}" if side else ""), nokkel)
        for m in svar.get("models", []):
            navn = m["name"].split("/", 1)[1]
            metoder = m.get("supportedGenerationMethods", [])
            if "image" not in navn or any(x in navn for x in ("embed", "tts", "audio", "live")):
                continue
            if navn.startswith("imagen") and "predict" in metoder:
                modeller.append((navn, "predict"))
            elif "generateContent" in metoder:
                modeller.append((navn, "generateContent"))
        side = svar.get("nextPageToken")
        if not side:
            break

    def rang(m):
        for i, ord_ in enumerate(FORETRUKNE):
            if ord_ in m[0]:
                return (i, "preview" in m[0], m[0])
        return (99, True, m[0])
    return sorted(modeller, key=rang)


def lag_bilde(nokkel: str, modell: str, metode: str, format_: str, prompt: str) -> tuple[bytes, str]:
    if metode == "predict":
        svar = kall(f"{API}/models/{modell}:predict", nokkel,
                    {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": format_}})
        p = svar["predictions"][0]
        return base64.b64decode(p["bytesBase64Encoded"]), p.get("mimeType", "image/png")
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": format_}}}
    try:
        svar = kall(f"{API}/models/{modell}:generateContent", nokkel, body)
    except RuntimeError as e:
        if "imageConfig" not in str(e) and "aspect" not in str(e).lower():
            raise
        body["generationConfig"].pop("imageConfig")
        body["contents"][0]["parts"][0]["text"] = f"Aspect ratio {format_}. " + prompt
        svar = kall(f"{API}/models/{modell}:generateContent", nokkel, body)
    for kand in svar.get("candidates", []):
        for del_ in kand.get("content", {}).get("parts", []):
            data = del_.get("inlineData") or del_.get("inline_data")
            if data and data.get("data"):
                return base64.b64decode(data["data"]), data.get("mimeType") or data.get("mime_type") or "image/png"
    grunn = (svar.get("candidates") or [{}])[0].get("finishReason") or svar.get("promptFeedback")
    raise RuntimeError(f"modellen returnerte ikke noe bilde ({grunn})")


def lagre(navn: str, data: bytes, mime: str) -> str:
    UT.mkdir(exist_ok=True)
    try:  # Komprimer til WebP hvis Pillow finnes
        from io import BytesIO
        from PIL import Image
        img = Image.open(BytesIO(data))
        img.thumbnail((2000, 2000))
        filnavn = f"{navn}.webp"
        img.save(UT / filnavn, "WEBP", quality=84, method=6)
    except ImportError:
        filnavn = f"{navn}.{'jpg' if 'jpeg' in mime else 'webp' if 'webp' in mime else 'png'}"
        (UT / filnavn).write_bytes(data)
    for gammel in UT.glob(f"{navn}.*"):
        if gammel.name != filnavn:
            gammel.unlink()
    return filnavn


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--bare", help="kommaseparert liste, f.eks. tre,nisse")
    ap.add_argument("--modell", help="bruk en bestemt modell")
    a = ap.parse_args()

    nokkel = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not nokkel:
        nokkel = getpass.getpass("Lim inn Gemini API-nøkkelen (vises ikke): ").strip()
    if not nokkel:
        sys.exit("Mangler nøkkel.")

    if a.modell:
        modeller = [(a.modell, "predict" if a.modell.startswith("imagen") else "generateContent")]
    else:
        print("Finner bildemodeller …")
        modeller = finn_modeller(nokkel)
        if not modeller:
            sys.exit("Fant ingen bildemodeller for denne nøkkelen.")
        print("  Tilgjengelige:", ", ".join(m for m, _ in modeller[:6]))

    valgte = [x.strip() for x in a.bare.split(",")] if a.bare else list(BILDER)
    manifest_fil = UT / "bilder.json"
    manifest = json.loads(manifest_fil.read_text(encoding="utf-8")) if manifest_fil.exists() else {}
    for navn in valgte:
        if navn not in BILDER:
            print(f"  Ukjent bilde: {navn}")
            continue
        format_, prompt = BILDER[navn]
        for modell, metode in modeller:
            try:
                print(f"  Lager {navn} ({format_}) med {modell} …", flush=True)
                data, mime = lag_bilde(nokkel, modell, metode, format_, prompt)
                manifest[navn] = lagre(navn, data, mime)
                print(f"    ✓ bilder/{manifest[navn]} ({len(data) // 1024} kB)")
                break
            except Exception as e:
                print(f"    ✗ {modell}: {e}")
                time.sleep(2)
        else:
            print(f"  Klarte ikke å lage {navn}.")
        manifest_fil.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("\nFerdig! Si fra til Claude, så bygges og publiseres siden med bildene.")


if __name__ == "__main__":
    main()
