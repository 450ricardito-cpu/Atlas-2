"""Genera copias 2x (supersampling Lanczos + enfoque suave) de los fondos.

Honesto: una foto 1344px no se convierte en captura 8K real; el 2x evita el
borroso en pantallas Retina/4K al escalar el navegador con mejor filtro.
Uso: python3 tools/make_2x_assets.py
"""
from pathlib import Path
from PIL import Image, ImageFilter
ROOT = Path(__file__).resolve().parent.parent
for rel in ("static/atlas_hero_bg.webp", "static/atlas_login_bg.webp"):
    src = ROOT / rel
    if not src.exists():
        continue
    im = Image.open(src).convert("RGB")
    big = im.resize((im.width * 2, im.height * 2), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    out = src.with_name(src.stem + "@2x.webp")
    big.save(out, "WEBP", quality=82, method=6)
    print(out.relative_to(ROOT), big.size, out.stat().st_size)
