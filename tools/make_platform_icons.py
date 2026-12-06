#!/usr/bin/env python3
# Cyber Universal Downloader (CUD)
# Author:    www.tca.ac.tz  <https://www.tca.ac.tz>
# Copyright: (c) 2026 www.tca.ac.tz
# License:   MIT (see LICENSE)    SPDX-License-Identifier: MIT

"""Generate simplified platform badges (assets/platforms/<id>.png).

These are simple, original stand-in marks in each service's brand colour. Product names and
colours belong to their respective owners and are used only to identify the source site.
To use an official logo instead, drop ``<id>.png`` or ``<id>.svg`` into ``assets/platforms/``.
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1] if len(sys.argv) > 1 else "src/cud/gui/assets/platforms"
N = 512                      # drawing resolution
K = N / 100.0                # abstract 100x100 coordinate space
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
WHITE = (255, 255, 255, 255)


def hexc(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


class Canvas:
    def __init__(self):
        self.img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def tile(self, c1, c2=None, shape="rr", inset=5, angle=135):
        c2 = c2 or c1
        arr = np.zeros((N, N, 4), dtype=np.uint8)
        yy, xx = np.mgrid[0:N, 0:N]
        t = (xx * math.cos(math.radians(angle - 90)) + yy * math.sin(math.radians(angle - 90)))
        t = (t - t.min()) / (t.max() - t.min())
        for i in range(3):
            arr[..., i] = (c1[i] * (1 - t) + c2[i] * t).astype(np.uint8)
        arr[..., 3] = 255
        grad = Image.fromarray(arr, "RGBA")
        mask = Image.new("L", (N, N), 0)
        md = ImageDraw.Draw(mask)
        box = (inset * K, inset * K, (100 - inset) * K, (100 - inset) * K)
        if shape == "circle":
            md.ellipse(box, fill=255)
        else:
            md.rounded_rectangle(box, radius=22 * K, fill=255)
        self.img.paste(grad, (0, 0), mask)

    def circle(self, cx, cy, r, fill):
        self.d.ellipse(((cx - r) * K, (cy - r) * K, (cx + r) * K, (cy + r) * K), fill=fill)

    def ellipse(self, box, fill, outline=None, width=0):
        self.d.ellipse(tuple(v * K for v in box), fill=fill, outline=outline, width=int(width * K))

    def rrect(self, box, r, fill, outline=None, width=0):
        self.d.rounded_rectangle(tuple(v * K for v in box), radius=r * K, fill=fill, outline=outline,
                                 width=int(width * K))

    def poly(self, pts, fill):
        self.d.polygon([(x * K, y * K) for x, y in pts], fill=fill)

    def line(self, pts, w, fill, joint="curve"):
        self.d.line([(x * K, y * K) for x, y in pts], fill=fill, width=int(w * K), joint=joint)

    def arc(self, box, a0, a1, w, fill):
        self.d.arc(tuple(v * K for v in box), a0, a1, fill=fill, width=int(w * K))

    def text(self, s, cx, cy, size, fill=WHITE):
        font = ImageFont.truetype(FONT, int(size * K))
        self.d.text((cx * K, cy * K), s, font=font, fill=fill, anchor="mm")

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        self.img.resize((128, 128), Image.LANCZOS).save(os.path.join(OUT, name + ".png"), optimize=True)


def cloud(c, fill, dy=0):
    c.circle(36, 58 + dy, 12, fill)
    c.circle(50, 48 + dy, 16, fill)
    c.circle(66, 56 + dy, 13, fill)
    c.rrect((26, 56 + dy, 78, 70 + dy), 7, fill)


def make():
    c = Canvas(); c.tile(hexc("#1fa2ff"), hexc("#7cf34a"), "circle")
    c.poly([(50, 20), (58, 42), (80, 50), (58, 58), (50, 80), (42, 58), (20, 50), (42, 42)], WHITE)
    c.poly([(76, 18), (79, 26), (87, 29), (79, 32), (76, 40), (73, 32), (65, 29), (73, 26)], WHITE)
    c.save("auto")

    c = Canvas(); c.rrect((6, 22, 94, 78), 18, hexc("#ff0000")); c.poly([(41, 36), (41, 64), (66, 50)], WHITE)
    c.save("youtube")

    c = Canvas(); c.tile(hexc("#fd8d32"), hexc("#a233c6"), angle=45)
    c.rrect((24, 24, 76, 76), 16, None, WHITE, 6); c.ellipse((37, 37, 63, 63), None, WHITE, 6)
    c.circle(66, 34, 4, WHITE); c.save("instagram")

    c = Canvas(); c.tile(hexc("#0b0b0f"))
    def note(dx, dy, col):
        c.line([(54 + dx, 24 + dy), (54 + dx, 62 + dy)], 8, col)
        c.circle(44 + dx, 64 + dy, 11, col)
        c.line([(54 + dx, 24 + dy), (60 + dx, 36 + dy), (72 + dx, 40 + dy)], 8, col)
    note(-3, -2, hexc("#25f4ee")); note(3, 2, hexc("#fe2c55")); note(0, 0, WHITE); c.save("tiktok")

    c = Canvas(); c.tile(hexc("#000000"))
    c.line([(28, 26), (72, 74)], 9, WHITE); c.line([(72, 26), (28, 74)], 5, WHITE); c.save("x")

    c = Canvas(); c.tile(hexc("#1877f2"), shape="circle", inset=4)
    c.text("f", 56, 56, 84); c.save("facebook")

    c = Canvas(); c.tile(hexc("#ff4500"), shape="circle", inset=4)
    c.ellipse((24, 42, 76, 74), WHITE); c.circle(26, 46, 7, WHITE); c.circle(74, 46, 7, WHITE)
    c.circle(40, 56, 5, hexc("#ff4500")); c.circle(60, 56, 5, hexc("#ff4500"))
    c.arc((38, 56, 62, 72), 20, 160, 2.6, hexc("#ff4500"))
    c.line([(50, 42), (56, 26), (68, 28)], 3, WHITE); c.circle(70, 28, 5, WHITE); c.save("reddit")

    c = Canvas(); c.tile(hexc("#1ab7ea")); c.text("v", 50, 54, 78); c.save("vimeo")

    c = Canvas(); c.tile(hexc("#9146ff"))
    c.poly([(26, 24), (76, 24), (76, 56), (64, 68), (52, 68), (42, 78), (42, 68), (26, 68)], WHITE)
    c.rrect((46, 34, 52, 52), 2, hexc("#9146ff")); c.rrect((60, 34, 66, 52), 2, hexc("#9146ff")); c.save("twitch")

    c = Canvas(); c.tile(hexc("#0066dc")); c.text("d", 52, 52, 80); c.save("dailymotion")

    c = Canvas(); c.tile(hexc("#ff5500")); cloud(c, WHITE, dy=-4)
    for i, x in enumerate((24, 30, 36)):
        c.line([(x, 66 - i * 2), (x, 78)], 3, WHITE)
    c.save("soundcloud")

    c = Canvas(); c.tile(hexc("#1da0c3")); c.poly([(22, 66), (58, 66), (78, 34), (42, 34)], WHITE); c.save("bandcamp")

    c = Canvas(); c.tile(hexc("#5000ff"), hexc("#52aad8")); cloud(c, WHITE, dy=-2)
    c.text("m", 50, 60, 22, hexc("#5000ff")); c.save("mixcloud")

    c = Canvas(); c.tile(hexc("#00a1d6"))
    c.rrect((22, 34, 78, 74), 12, WHITE); c.line([(36, 24), (42, 34)], 4, WHITE); c.line([(64, 24), (58, 34)], 4, WHITE)
    c.line([(34, 50), (40, 54)], 4, hexc("#00a1d6")); c.line([(66, 50), (60, 54)], 4, hexc("#00a1d6")); c.save("bilibili")

    c = Canvas(); c.tile(hexc("#85c742"), shape="circle", inset=4)
    c.text("R", 51, 53, 66); c.save("rumble")

    c = Canvas(); c.tile(hexc("#ef1970"), hexc("#f9a23b"), "circle", inset=4)
    c.arc((26, 26, 74, 74), 0, 360, 9, WHITE); c.circle(50, 50, 7, WHITE); c.save("odysee")

    c = Canvas(); c.tile(hexc("#0f90fa")); c.text("s", 50, 52, 80); c.save("streamable")

    c = Canvas(); c.rrect((6, 26, 94, 74), 12, hexc("#e62b1e")); c.text("TED", 50, 50, 28); c.save("ted")

    c = Canvas(); c.tile(hexc("#2b2f3a"))
    c.poly([(50, 20), (78, 34), (22, 34)], WHITE)
    for x in (28, 41, 54, 67):
        c.rrect((x, 40, x + 7, 66), 1.5, WHITE)
    c.rrect((22, 70, 78, 77), 2, WHITE); c.save("archive")

    c = Canvas(); c.tile(hexc("#1bb76e"), shape="circle", inset=4)
    c.circle(50, 32, 8, WHITE); c.rrect((42, 46, 58, 76), 5, WHITE); c.save("imgur")

    c = Canvas(); c.tile(hexc("#1b2333")); c.circle(34, 50, 15, hexc("#0063dc")); c.circle(66, 50, 15, hexc("#ff0084")); c.save("flickr")

    c = Canvas(); c.tile(hexc("#05cc47")); c.text("D", 50, 52, 66); c.save("deviantart")

    c = Canvas(); c.tile(hexc("#0096fa")); c.text("p", 50, 50, 78); c.save("pixiv")

    c = Canvas(); c.tile(hexc("#13aff0"))
    c.poly([(22, 70), (46, 28), (58, 28), (34, 70)], WHITE); c.poly([(58, 52), (78, 70), (44, 70)], WHITE); c.save("artstation")

    c = Canvas(); c.tile(hexc("#e60023"), shape="circle", inset=4); c.text("P", 52, 52, 74); c.save("pinterest")

    c = Canvas(); c.tile(hexc("#36465d")); c.text("t", 50, 52, 76); c.save("tumblr")

    c = Canvas(); c.tile(hexc("#1f8bff"), hexc("#20e3b2"))
    c.poly([(42, 22), (58, 22), (58, 46), (70, 46), (50, 68), (30, 46), (42, 46)], WHITE)
    c.rrect((24, 68, 76, 76), 3, WHITE); c.save("direct")

    c = Canvas(); c.tile(hexc("#232a3b"))
    c.arc((26, 24, 74, 72), 180, 360, 15, hexc("#c9d1e3")); c.line([(32, 48), (32, 66)], 15, hexc("#c9d1e3"))
    c.line([(68, 48), (68, 66)], 15, hexc("#c9d1e3")); c.rrect((25, 62, 39, 74), 2, hexc("#ff4d5e"))
    c.rrect((61, 62, 75, 74), 2, hexc("#4da3ff")); c.save("torrent")

    c = Canvas(); c.tile(hexc("#1fa2ff"), hexc("#0b4fd8"), "circle", inset=4)
    c.arc((22, 22, 78, 78), 0, 360, 3.5, WHITE); c.arc((38, 22, 62, 78), 0, 360, 3.5, WHITE)
    c.line([(22, 50), (78, 50)], 3.5, WHITE); c.line([(27, 34), (73, 34)], 3.5, WHITE); c.line([(27, 66), (73, 66)], 3.5, WHITE)
    c.save("website")


if __name__ == "__main__":
    make()
    print("icons written to", OUT)
