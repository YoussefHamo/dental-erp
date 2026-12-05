"""Reading an uncompressed DICOM x-ray: a preview PNG and a short, whitelisted set of facts.

This is the one place the server decodes an upload (docs/SECURITY.md s6). Three rules hold here:

* The pixel count is checked from the header BEFORE anything is decoded, so a small file cannot
  expand into gigabytes.
* Only the tags in `_meta` are ever copied out. The DICOM patient name, ID, birth date and every
  other tag that could belong to another person are never read into a row, a log line or an error.
* Nothing derived from pixel data is logged. A parse failure logs the exception type, never its
  text, because pydicom messages can carry file content.

Compressed transfer syntaxes are refused: no codec is installed on purpose.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from django.core.files.uploadedfile import UploadedFile

from apps.core.errors import ValidationFailed

logger = logging.getLogger(__name__)

# One place to change: a single frame may hold at most this many samples (rows x columns x
# samples per pixel). 64 million is an 8000 x 8000 greyscale image, far above any dental sensor
# or panoramic export, and keeps the decoded array under 128 MB.
MAX_DICOM_SAMPLES = 64_000_000
PREVIEW_MAX_SIDE = 2400

_TOKEN = re.compile(r"^[A-Z0-9_ ]{1,16}$")


@dataclass
class Rendered:
    png: bytes
    meta: dict = field(default_factory=dict)


def _refuse(message: str, code: str) -> ValidationFailed:
    return ValidationFailed(message, field_errors={"file": [message]}, code=code)


def _text(value, limit: int) -> str:
    """Printable text only, no control characters, trimmed."""
    out = "".join(ch for ch in str(value) if ch.isprintable()).strip()
    return out[:limit]


def _study_date(ds) -> str:
    raw = str(ds.get("StudyDate", "") or "")
    if len(raw) == 8 and raw.isdigit():
        try:
            return date(int(raw[:4]), int(raw[4:6]), int(raw[6:])).isoformat()
        except ValueError:
            return ""
    return ""


def _meta(ds, frames: int) -> dict:
    """The whitelist. Nothing else is ever read from the dataset."""
    modality = _text(ds.get("Modality", ""), 16).upper()
    body_part = _text(ds.get("BodyPartExamined", ""), 16).upper()
    device = " ".join(
        p
        for p in (
            _text(ds.get("Manufacturer", ""), 40),
            _text(ds.get("ManufacturerModelName", ""), 40),
        )
        if p
    )
    return {
        "modality": modality if _TOKEN.match(modality) else "",
        "study_date": _study_date(ds),
        "body_part": body_part if _TOKEN.match(body_part) else "",
        "device": device,
        "number_of_frames": frames,
        "samples_per_pixel": int(ds.get("SamplesPerPixel", 1) or 1),
        "rows": int(ds.get("Rows", 0) or 0),
        "columns": int(ds.get("Columns", 0) or 0),
    }


def _first(value, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        if hasattr(value, "__iter__") and not isinstance(value, (str, bytes)):
            value = list(value)[0]
        return float(value)
    except (TypeError, ValueError, IndexError):
        return default


def _to_8bit(values: np.ndarray, lo: float, hi: float) -> np.ndarray:
    span = hi - lo
    if span <= 0:
        return np.zeros(values.shape, dtype=np.uint8)
    scaled = (values.astype(np.float64) - lo) / span
    return (np.clip(scaled, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def render_pixels(ds, pixels: np.ndarray) -> np.ndarray:
    """An 8-bit array (greyscale or RGB) the way a viewer would first show this image."""
    photometric = str(ds.get("PhotometricInterpretation", "")).strip()
    if photometric in ("MONOCHROME1", "MONOCHROME2"):
        slope = _first(ds.get("RescaleSlope"), 1.0)
        intercept = _first(ds.get("RescaleIntercept"), 0.0)
        values = pixels.astype(np.float64) * slope + intercept
        centre = _first(ds.get("WindowCenter"), float("nan"))
        width = _first(ds.get("WindowWidth"), float("nan"))
        if not (np.isnan(centre) or np.isnan(width)) and width >= 1:
            lo, hi = centre - width / 2.0, centre + width / 2.0
        else:  # no usable window: show the whole range the pixels actually use
            lo, hi = float(values.min()), float(values.max())
        out = _to_8bit(values, lo, hi)
        return 255 - out if photometric == "MONOCHROME1" else out
    if photometric in ("RGB", "YBR_FULL"):
        if photometric == "YBR_FULL":
            from pydicom.pixels import convert_color_space

            pixels = convert_color_space(pixels, "YBR_FULL", "RGB")
        if pixels.dtype == np.uint8:
            return pixels
        return _to_8bit(pixels, 0.0, float(pixels.max()) or 1.0)
    raise _refuse(
        "This DICOM uses a colour model the app cannot show. Export it as an image.",
        "dicom_unsupported_photometric",
    )


def render(upload: UploadedFile) -> Rendered:
    """Parse and render, or raise a ValidationFailed with an honest code. Never half-succeeds."""
    import pydicom
    from PIL import Image

    data = upload.read()
    upload.seek(0)
    try:
        ds = pydicom.dcmread(io.BytesIO(data), force=False)
        syntax = ds.file_meta.TransferSyntaxUID
    except Exception as exc:  # noqa: BLE001 - the text of a pydicom error can carry file content
        logger.warning("dicom parse failed: %s", type(exc).__name__)
        raise _refuse("The DICOM file could not be read.", "dicom_unreadable") from None

    if syntax.is_compressed:
        raise _refuse(
            "The DICOM file is compressed. Export an image or an uncompressed DICOM.",
            "dicom_compressed_unsupported",
        )
    if "PixelData" not in ds:
        raise _refuse("The DICOM file has no image in it.", "dicom_no_pixel_data")

    frames = int(ds.get("NumberOfFrames", 1) or 1)
    rows = int(ds.get("Rows", 0) or 0)
    columns = int(ds.get("Columns", 0) or 0)
    samples = int(ds.get("SamplesPerPixel", 1) or 1)
    if rows <= 0 or columns <= 0 or frames <= 0 or rows * columns * samples > MAX_DICOM_SAMPLES:
        raise _refuse("The DICOM image is larger than the app can show.", "dicom_image_too_large")

    try:
        from pydicom.pixels import pixel_array

        pixels = pixel_array(ds, index=0) if frames > 1 else pixel_array(ds)
        shown = render_pixels(ds, pixels)
        image = Image.fromarray(shown)
        if max(image.size) > PREVIEW_MAX_SIDE:
            image.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.save(out, format="PNG")
    except ValidationFailed:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("dicom render failed: %s", type(exc).__name__)
        raise _refuse("The DICOM image could not be decoded.", "dicom_unreadable") from None
    return Rendered(png=out.getvalue(), meta=_meta(ds, frames))
