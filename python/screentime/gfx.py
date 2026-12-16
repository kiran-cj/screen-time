"""A small drawing surface the window paints on, in logical (96 dpi) pixels.

:class:`Canvas` is the interface. ``gfx_win.GdipCanvas`` implements it with GDI+ and GDI on
Windows; :class:`PilCanvas` implements it with Pillow, so the window can be rendered and checked
on any OS (tests, README screenshots). Pillow is only needed for that, never at run time.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Font:
    size: float
    bold: bool = False
    mono: bool = False
    spacing: float = 0.0
    """Extra space after each character, in logical px."""


class Canvas:
    """Everything the window draws. Colours are ``#RRGGBB``; ``alpha`` is 0..1."""

    scale: float = 1.0

    def rect(self, x, y, w, h, color, alpha=1.0, radius=0.0, top_only=False) -> None:
        raise NotImplementedError

    def frame(self, x, y, w, h, color, radius=0.0, width=1.0, alpha=1.0) -> None:
        """Outline of a (rounded) rectangle, drawn just inside its bounds."""
        raise NotImplementedError

    def circle(self, cx, cy, r, color, alpha=1.0) -> None:
        raise NotImplementedError

    def ring(self, cx, cy, r, color, width=1.0, alpha=1.0) -> None:
        raise NotImplementedError

    def line(self, x1, y1, x2, y2, color, width=1.0, dash=None, alpha=1.0) -> None:
        raise NotImplementedError

    def polygon(self, points, color, alpha=1.0) -> None:
        raise NotImplementedError

    def polyline(self, points, color, width=1.0, alpha=1.0) -> None:
        raise NotImplementedError

    def text(self, x, y, w, h, s, font: Font, color, align="l") -> None:
        """Draw ``s`` centred vertically in the box. Too wide for ``w`` -> cut with an ellipsis.
        ``align`` is ``l``, ``c`` or ``r`` within the box."""
        raise NotImplementedError

    def measure(self, s, font: Font) -> float:
        raise NotImplementedError

    def icon(self, key, x, y, size) -> bool:
        """Draw the app icon for ``key``; False if there is none."""
        return False

    def bitmap(self, img, x, y, w, h, smooth=True) -> None:
        """Draw an :class:`screentime.iconimage.Rgba` stretched to the box; ``smooth`` False keeps
        hard pixel edges."""

    def push_clip(self, x, y, w, h) -> None:
        raise NotImplementedError

    def pop_clip(self) -> None:
        raise NotImplementedError

    # Shared helper: shorten to fit, used by both backends.
    def fit(self, s: str, font: Font, w: float) -> str:
        if w is None or self.measure(s, font) <= w:
            return s
        lo, hi = 0, len(s)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.measure(s[:mid].rstrip() + "…", font) <= w:
                lo = mid
            else:
                hi = mid - 1
        return s[:lo].rstrip() + "…"


def _rgba(color: str, alpha: float) -> tuple[int, int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), round(255 * max(0.0, min(1.0, alpha)))


class PilCanvas(Canvas):
    """Pillow backend. ``icons`` maps a key to a square RGBA image."""

    FONT_FILES = {
        (False, False): ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "tahoma.ttf"],
        (True, False): ["DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                        "tahomabd.ttf"],
        (False, True): ["DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                        "consola.ttf"],
    }

    def __init__(self, width: int, height: int, scale: float = 2.0, bg: str = "#000000", icons=None):
        from PIL import Image, ImageDraw

        self._Image = Image
        self._ImageDraw = ImageDraw
        self.scale = scale
        self.image = Image.new("RGBA", (round(width * scale), round(height * scale)), _rgba(bg, 1))
        self._layers: list[tuple[object, tuple[int, int, int, int]]] = []
        self._target = self.image
        self._draw = ImageDraw.Draw(self.image, "RGBA")
        self._fonts: dict = {}
        self.icons = icons or {}

    # ------------------------------------------------------------- helpers

    def _s(self, *values):
        return [v * self.scale for v in values]

    def _font(self, font: Font):
        from PIL import ImageFont

        key = (font.size, font.bold, font.mono)
        if key not in self._fonts:
            for name in self.FONT_FILES[(font.bold and not font.mono, font.mono)]:
                try:
                    self._fonts[key] = ImageFont.truetype(name, round(font.size * self.scale))
                    break
                except OSError:
                    continue
            else:
                self._fonts[key] = ImageFont.load_default(round(font.size * self.scale))
        return self._fonts[key]

    # -------------------------------------------------------------- shapes

    def rect(self, x, y, w, h, color, alpha=1.0, radius=0.0, top_only=False):
        if w <= 0 or h <= 0:
            return
        x0, y0, x1, y1 = self._s(x, y, x + w, y + h)
        r = min(radius * self.scale, (x1 - x0) / 2, (y1 - y0) / 2)
        fill = _rgba(color, alpha)
        draw, layer = self._draw, None
        if alpha < 1:
            # ImageDraw replaces RGBA pixels rather than blending, so draw translucent fills on a
            # layer and composite it.
            layer = self._Image.new("RGBA", self._target.size, (0, 0, 0, 0))
            draw = self._ImageDraw.Draw(layer, "RGBA")
        if r < 0.5:
            draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=fill)
        else:
            corners = (True, True, False, False) if top_only else None
            draw.rounded_rectangle([x0, y0, x1 - 1, y1 - 1], radius=r, fill=fill, corners=corners)
        if layer is not None:
            self._target.alpha_composite(layer)

    def frame(self, x, y, w, h, color, radius=0.0, width=1.0, alpha=1.0):
        x0, y0, x1, y1 = self._s(x, y, x + w, y + h)
        r = min(radius * self.scale, (x1 - x0) / 2, (y1 - y0) / 2)
        self._draw.rounded_rectangle([x0, y0, x1 - 1, y1 - 1], radius=r, outline=_rgba(color, alpha),
                                     width=max(1, round(width * self.scale)))

    def circle(self, cx, cy, r, color, alpha=1.0):
        x0, y0, x1, y1 = self._s(cx - r, cy - r, cx + r, cy + r)
        self._draw.ellipse([x0, y0, x1 - 1, y1 - 1], fill=_rgba(color, alpha))

    def ring(self, cx, cy, r, color, width=1.0, alpha=1.0):
        x0, y0, x1, y1 = self._s(cx - r, cy - r, cx + r, cy + r)
        self._draw.ellipse([x0, y0, x1 - 1, y1 - 1], outline=_rgba(color, alpha),
                           width=max(1, round(width * self.scale)))

    def line(self, x1, y1, x2, y2, color, width=1.0, dash=None, alpha=1.0):
        fill = _rgba(color, alpha)
        wpx = max(1, round(width * self.scale))
        if not dash:
            self._draw.line(self._s(x1, y1, x2, y2), fill=fill, width=wpx)
            return
        on, off = dash
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        pos = 0.0
        while pos < length:
            end = min(length, pos + on)
            a, b = pos / length, end / length
            self._draw.line(self._s(x1 + (x2 - x1) * a, y1 + (y2 - y1) * a,
                                    x1 + (x2 - x1) * b, y1 + (y2 - y1) * b), fill=fill, width=wpx)
            pos += on + off

    def polygon(self, points, color, alpha=1.0):
        self._draw.polygon([(x * self.scale, y * self.scale) for x, y in points], fill=_rgba(color, alpha))

    def polyline(self, points, color, width=1.0, alpha=1.0):
        self._draw.line([(x * self.scale, y * self.scale) for x, y in points], fill=_rgba(color, alpha),
                        width=max(1, round(width * self.scale)), joint="curve")

    # ---------------------------------------------------------------- text

    def measure(self, s, font):
        f = self._font(font)
        return f.getlength(s) / self.scale + font.spacing * len(s)

    def text(self, x, y, w, h, s, font, color, align="l"):
        if not s:
            return
        s = self.fit(s, font, w)
        tw = self.measure(s, font)
        if align == "c" and w is not None:
            x += (w - tw) / 2
        elif align == "r" and w is not None:
            x += w - tw
        f = self._font(font)
        fill = _rgba(color, 1)
        cy = (y + h / 2) * self.scale
        if not font.spacing:
            self._draw.text((x * self.scale, cy), s, font=f, fill=fill, anchor="lm")
            return
        px = x * self.scale
        for ch in s:
            self._draw.text((px, cy), ch, font=f, fill=fill, anchor="lm")
            px += f.getlength(ch) + font.spacing * self.scale

    def icon(self, key, x, y, size):
        img = self.icons.get(key)
        if img is None:
            return False
        px = round(size * self.scale)
        img = img.resize((px, px), self._Image.LANCZOS)
        self._target.alpha_composite(img, (round(x * self.scale), round(y * self.scale)))
        return True

    def bitmap(self, img, x, y, w, h, smooth=True):
        pil = img.cache.get("pil")
        if pil is None:
            pil = img.cache["pil"] = self._Image.frombytes("RGBA", (img.width, img.height), img.data)
        size = (max(1, round(w * self.scale)), max(1, round(h * self.scale)))
        if size != pil.size:
            pil = pil.resize(size, self._Image.LANCZOS if smooth else self._Image.NEAREST)
        self._target.alpha_composite(pil, (round(x * self.scale), round(y * self.scale)))

    # ---------------------------------------------------------------- clip

    def push_clip(self, x, y, w, h):
        box = tuple(round(v) for v in self._s(x, y, x + w, y + h))
        layer = self._Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        self._layers.append((self._target, box))
        self._target = layer
        self._draw = self._ImageDraw.Draw(layer, "RGBA")

    def pop_clip(self):
        layer = self._target
        parent, box = self._layers.pop()
        parent.alpha_composite(layer.crop(box), (box[0], box[1]))
        self._target = parent
        self._draw = self._ImageDraw.Draw(parent, "RGBA")

    def save(self, path) -> None:
        self.image.convert("RGB").save(path)
