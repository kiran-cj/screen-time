"""Custom icon image work: resizing, styles, rounding and the PNG codec (pure Python)."""

import pytest

from screentime import iconimage as ii


def solid(w, h, rgba):
    return ii.Rgba(w, h, bytes(rgba) * (w * h))


def gradient(w, h):
    data = bytearray()
    for y in range(h):
        for x in range(w):
            data += bytes((x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), 128, 255))
    return ii.Rgba(w, h, bytes(data))


def test_png_round_trip():
    img = gradient(37, 21)
    blob = ii.encode_png(img)
    assert blob.startswith(b"\x89PNG")
    back = ii.decode_png(blob)
    assert (back.width, back.height, back.data) == (37, 21, img.data)


def test_decode_png_reads_filtered_rgb_from_pillow(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    import io

    src = Image.new("RGB", (20, 10))
    for x in range(20):
        for y in range(10):
            src.putpixel((x, y), (x * 12, y * 25, (x + y) * 8))
    buf = io.BytesIO()
    src.save(buf, "PNG", optimize=True)
    img = ii.decode_png(buf.getvalue())
    assert img.pixel(5, 3) == (60, 75, 64, 255)


def test_smooth_resize_averages_and_ignores_transparent_colour():
    # Left half red, right half blue: shrunk to one pixel it is purple.
    data = bytearray()
    for _ in range(4):
        data += bytes((255, 0, 0, 255)) * 2 + bytes((0, 0, 255, 255)) * 2
    assert ii.resize(ii.Rgba(4, 4, bytes(data)), 1, 1).pixel(0, 0) == (128, 0, 128, 255)
    # A transparent pixel's colour must not tint the edge.
    edge = ii.Rgba(2, 1, bytes((255, 255, 255, 255, 0, 0, 0, 0)))
    assert ii.resize(edge, 1, 1).pixel(0, 0) == (255, 255, 255, 128)


def test_nearest_resize_keeps_hard_pixels():
    img = ii.Rgba(2, 1, bytes((255, 0, 0, 255, 0, 0, 255, 255)))
    big = ii.resize(img, 8, 4, smooth=False)
    assert big.pixel(3, 2) == (255, 0, 0, 255) and big.pixel(4, 2) == (0, 0, 255, 255)


def test_fit_source_only_shrinks():
    assert ii.fit_source(gradient(40, 20)).width == 40
    big = ii.fit_source(gradient(600, 300))
    assert (big.width, big.height) == (256, 128)


def test_pixel_style_is_a_grid_with_few_colours():
    icon = ii.make_icon(gradient(128, 128), ii.Crop(0, 0, 128), ii.PIXEL)
    assert (icon.width, icon.height) == (ii.ICON_PX, ii.ICON_PX)
    colours = {icon.pixel(x, y) for x in range(64) for y in range(64)}
    assert len(colours) <= ii.PIXEL_COLORS
    # Each grid cell (4 x 4 px at 64 px) is one flat colour.
    assert {icon.pixel(x, y) for x in range(4, 8) for y in range(8, 12)} == {icon.pixel(4, 8)}


def test_smooth_style_keeps_gradients():
    icon = ii.make_icon(gradient(128, 128), ii.Crop(0, 0, 128))
    assert len({icon.pixel(x, 0) for x in range(64)}) > 40


def test_rounded_corners_clear_the_corners_only():
    icon = ii.make_icon(solid(64, 64, (10, 20, 30, 255)), ii.Crop(0, 0, 64), rounded=True)
    assert icon.pixel(0, 0)[3] == 0 and icon.pixel(63, 63)[3] == 0
    assert icon.pixel(32, 32)[3] == 255 and icon.pixel(32, 0)[3] == 255


def test_crop_picks_the_region():
    img = ii.Rgba(2, 1, bytes((255, 0, 0, 255, 0, 255, 0, 255)))
    right = ii.make_icon(img, ii.Crop(1, 0, 1), px=4)
    assert right.pixel(2, 2) == (0, 255, 0, 255)


def test_crops_are_kept_inside_the_image():
    img = gradient(100, 50)
    assert ii.default_crop(img) == ii.Crop(25, 0, 50)
    assert ii.clamp_crop(img, ii.Crop(90, 40, 80)) == ii.Crop(50, 0, 50)
    assert ii.Crop.parse(ii.Crop(1, 2, 3).text()) == ii.Crop(1, 2, 3)
    assert ii.Crop.parse("junk") is None


def test_at_size_uses_the_style():
    icon = ii.make_icon(gradient(64, 64), ii.Crop(0, 0, 64), ii.PIXEL)
    small = ii.at_size(icon, 16, ii.PIXEL)
    assert small.width == 16 and small.pixel(0, 0) == icon.pixel(0, 0)
