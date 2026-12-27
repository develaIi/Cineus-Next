"""Decode only supported poster formats; enforce limits before allocating pixel buffers."""

import numpy as np
import skia


def decode(data: bytes, *, stored: bool = False):
    if len(data) > 16 * 1024**2:
        raise ValueError("size")
    webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if not webp and (stored or not data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))):
        raise ValueError("image")
    try:
        codec = skia.Codec.MakeFromData(data)
    except RuntimeError as err:
        raise ValueError("image") from err
    if codec is None or codec.getEncodedFormat() not in (skia.kJPEG, skia.kPNG, skia.kWEBP):
        raise ValueError("image")
    info = codec.getInfo()
    w, h = info.width(), info.height()
    if min(w, h) < 1 or w * h > 24_000_000:
        raise ValueError("pixels")
    rgba = skia.ColorType.kRGBA_8888_ColorType
    target = skia.ImageInfo.Make(w, h, rgba, skia.AlphaType.kUnpremul_AlphaType)
    pixels = np.empty((h, w, 4), dtype=np.uint8)
    if codec.getPixels(target, pixels, w * 4) != skia.Codec.kSuccess:
        raise ValueError("image")
    # EXIF 5–8 exchange axes before the horizontal and vertical reflections.
    orientation = int(codec.getOrigin())
    if orientation >= 5:
        pixels = pixels.transpose(1, 0, 2)
    if orientation in (2, 3, 6, 7):
        pixels = pixels[:, ::-1]
    if orientation in (3, 4, 7, 8):
        pixels = pixels[::-1]
    return skia.Image.fromarray(np.ascontiguousarray(pixels), colorType=rgba, copy=True)


def encode(image, quality=92):
    result = image.encodeToData(skia.kWEBP, quality)
    if result is None:
        raise ValueError("image")
    data = bytes(result)
    if len(data) > 16 * 1024**2:
        raise ValueError("size")
    return data


def miniature(data: bytes):
    image = decode(data, stored=True)
    w, h = image.width(), image.height()
    scale = min(400 / w, 600 / h, 1.0)
    if scale < 1:
        image = image.resize(
            max(1, round(w * scale)),
            max(1, round(h * scale)),
            skia.SamplingOptions(skia.CubicResampler.Mitchell()),
        )
    return encode(image, 80)
