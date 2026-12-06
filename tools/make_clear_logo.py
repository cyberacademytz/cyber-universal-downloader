#!/usr/bin/env python3
# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Create a transparent-background version of the CUD logo (used in the sidebar)."""
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

src_path, out_path = sys.argv[1], sys.argv[2]
rgb = Image.open(src_path).convert("RGB")
w, h = rgb.size
bg = np.array([0, 4, 12])

# The penguin's black body is almost the background colour, so it is protected by a hand-made silhouette.
PENGUIN = [(1155, 382), (1105, 440), (1100, 490), (1080, 570), (1050, 640), (1020, 700), (970, 760),
           (965, 810), (1000, 840), (1110, 850), (1200, 845), (1240, 830), (1300, 840), (1370, 860),
           (1395, 780), (1370, 720), (1360, 670), (1340, 610), (1280, 540), (1260, 490), (1230, 420),
           (1180, 385)]
protect_img = Image.new("L", rgb.size, 0)
ImageDraw.Draw(protect_img).polygon(PENGUIN, fill=255)
protect_img = protect_img.filter(ImageFilter.MaxFilter(9))
protect = np.array(protect_img) > 0

flood = rgb.copy()
ImageDraw.Draw(flood).bitmap((0, 0), protect_img, fill=(255, 255, 255))
for seed in [(1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2), (w // 2, 1), (w // 2, h - 2)]:
    ImageDraw.floodfill(flood, seed, (255, 0, 255), thresh=34)
arr = np.array(rgb).astype(int)
exterior = (np.array(flood) == np.array([255, 0, 255])).all(axis=2)

# Soft band: pixels close to the exterior fade out according to how far they are from the background colour.
ext_img = Image.fromarray((exterior * 255).astype("uint8"))
band = np.array(ext_img.filter(ImageFilter.MaxFilter(61))) > 0
dist = np.abs(arr - bg).max(axis=2)
soft = np.clip((dist - 30) / 90.0, 0, 1)
alpha = np.where(exterior, 0.0, np.where(band, soft, 1.0))
alpha = np.where(protect, 1.0, alpha)
alpha_img = Image.fromarray((alpha * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2))

out = rgb.convert("RGBA")
out.putalpha(alpha_img)
bbox = out.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
out = out.crop(bbox)
out.save(out_path, optimize=True)
print("saved", out_path, out.size)
