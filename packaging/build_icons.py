"""Generate native icons and web favicon from the circular WolfKatharsis icon."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "docs" / "assets"
OUT_DIR = REPO_ROOT / "packaging" / "assets"
FRONTEND_PUBLIC = REPO_ROOT / "frontend" / "public"

ICO_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def find_source_icon() -> Path:
    for candidate in (
        ASSETS_DIR / "wolfkatharsis-icon-circle.png",
        ASSETS_DIR / "wolfkatharsis-icon-circle.jpeg",
        ASSETS_DIR / "wolfkatharsis-icon-circle.jpg",
    ):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"Source icon not found in {ASSETS_DIR} (expected wolfkatharsis-icon-circle.png/.jpeg)"
    )


def main() -> None:
    source = find_source_icon()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRONTEND_PUBLIC.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as img:
        rgba = img.convert("RGBA")

        # 512x512 PNG for packaging/assets
        png_512 = rgba.resize((512, 512), Image.Resampling.LANCZOS)
        png_512.save(OUT_DIR / "wolfkatharsis.png", format="PNG")

        # Multi-resolution Windows ICO
        ico_path = OUT_DIR / "wolfkatharsis.ico"
        png_512.save(ico_path, format="ICO", sizes=ICO_SIZES)

        # 192x192 web favicon
        fav_192 = rgba.resize((192, 192), Image.Resampling.LANCZOS)
        fav_192.save(FRONTEND_PUBLIC / "favicon.png", format="PNG")

    print(f"Generated icons from {source.name}:")
    print(f"  - {OUT_DIR / 'wolfkatharsis.ico'}")
    print(f"  - {OUT_DIR / 'wolfkatharsis.png'}")
    print(f"  - {FRONTEND_PUBLIC / 'favicon.png'}")


if __name__ == "__main__":
    main()
