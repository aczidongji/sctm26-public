#!/usr/bin/env python3
"""Crop only verified vertical white margins; never resize or resample content."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import academic_blue_theme as AB

def content_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    background.alpha_composite(rgba)
    gray = np.asarray(background.convert("L"))
    ys, xs = np.where(gray < 245)
    if len(xs) == 0:
        raise ValueError("image contains no visible content")
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--figures-dir", type=Path, required=True)
    args = parser.parse_args()

    for stem, crop_spec in AB.VERTICAL_CROPS.items():
        name = f"{stem}.png"
        path = args.figures_dir / name
        svg_path = args.figures_dir / "src" / f"{stem}.svg"
        image = Image.open(path)
        width, height = image.size
        left, top, right, bottom = content_bbox(image)
        if top <= 25 and (height - 1 - bottom) <= 25:
            print(f"{name}: already cropped, skipped")
            continue

        top_crop = crop_spec["top"]
        bottom_crop = crop_spec["bottom"]
        if top_crop > top - 20:
            raise ValueError(f"{name}: top crop would enter the 20px content safety margin")
        if bottom_crop > (height - 1 - bottom) - 20:
            raise ValueError(f"{name}: bottom crop would enter the 20px content safety margin")

        AB.apply_vertical_crop(path, svg_path, stem)
        with Image.open(path) as cropped:
            new_left, new_top, new_right, new_bottom = content_bbox(cropped)
            new_width, new_height = cropped.size
        print(
            name,
            f"{width}x{height} -> {new_width}x{new_height}",
            f"crop_top={top_crop} crop_bottom={bottom_crop}",
            f"new_content_margins="
            f"{new_left},{new_top},{new_width - 1 - new_right},{new_height - 1 - new_bottom}",
        )


if __name__ == "__main__":
    main()
