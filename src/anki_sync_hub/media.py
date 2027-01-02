from __future__ import annotations

import html
import re
from pathlib import PurePosixPath

# Anki silently skips files over 100 MB, and its uploads slow down sharply well before that.
MAX_MEDIA_BYTES = 50 * 1024 * 1024

# The formats Anki's own editor accepts, except Flash.
_MIME_TYPES = {
    ".avif": "image/avif",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".spx": "audio/ogg",
    ".wav": "audio/wav",
    ".3gp": "video/3gpp",
    ".avi": "video/x-msvideo",
    ".flv": "video/x-flv",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".mp4": "video/mp4",
    ".mpeg": "video/mpeg",
    ".mpg": "video/mpeg",
    ".ogv": "video/ogg",
    ".ogx": "video/ogg",
    ".webm": "video/webm",
}
# Extensions that are replaced, not kept as part of the name, when the content differs.
_KNOWN_EXTENSIONS = _MIME_TYPES.keys() | {
    ".bmp",
    ".heic",
    ".heif",
    ".m4b",
    ".m4v",
    ".swf",
    ".tif",
    ".tiff",
    ".weba",
    ".wma",
}
_HEIF_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}


def _is_svg(data: bytes) -> bool:
    head = data[:4096].removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    while True:
        for start, end in ((b"<?xml", b"?>"), (b"<!--", b"-->"), (b"<!doctype svg", b">")):
            if head.startswith(start):
                head = head.partition(end)[2].lstrip()
                break
        else:
            return head.startswith(b"<svg")


def _is_mpeg_audio_frame(data: bytes) -> bool:
    if len(data) < 4 or data[0] != 0xFF or data[1] & 0xE0 != 0xE0:
        return False
    version = data[1] >> 3 & 3
    layer = data[1] >> 1 & 3
    # Version 1, layers 0 and 3 (Layer I), bitrate 15, and sample rate 3 are not valid MP3.
    return version != 1 and layer in {1, 2} and data[2] >> 4 != 15 and data[2] >> 2 & 3 != 3


def _iso_media_extensions(data: bytes) -> tuple[str, ...]:
    """Identify MP4-family files from the brands in their leading ftyp box."""
    box = data[: min(int.from_bytes(data[:4]), 4096)]
    major = data[8:12]
    brands = {major} | {box[i : i + 4] for i in range(16, len(box), 4)}
    if brands & {b"avif", b"avis"}:
        return (".avif",)
    if brands & _HEIF_BRANDS:
        raise ValueError("HEIC images do not display in Anki. Convert the image to JPEG first.")
    if major in {b"M4A ", b"M4B "}:
        default = ".m4a"
    elif major == b"qt  ":
        default = ".mov"
    elif major.startswith(b"3g"):
        default = ".3gp"
    else:
        default = ".mp4"
    return (default, ".mp4", ".m4a", ".mov", ".3gp")


def _detect_extensions(data: bytes) -> tuple[str, ...]:
    """Return the extensions that suit the content, preferred one first."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return (".png",)
    if data.startswith(b"\xff\xd8\xff"):
        return (".jpg", ".jpeg")
    if data.startswith((b"GIF87a", b"GIF89a")):
        return (".gif",)
    if data.startswith(b"RIFF"):
        riff = {b"WEBP": ".webp", b"WAVE": ".wav", b"AVI ": ".avi"}.get(data[8:12])
        return (riff,) if riff else ()
    if data[4:8] == b"ftyp":
        return _iso_media_extensions(data)
    if data[4:8] in {b"moov", b"mdat", b"wide"}:
        return (".mov",)
    if data.startswith(b"OggS"):
        first_page = data[:128]
        if b"theora" in first_page:
            return (".ogv", ".ogg", ".ogx")
        default = ".opus" if b"OpusHead" in first_page else ".ogg"
        return (default, ".ogg", ".oga", ".opus", ".spx", ".ogx", ".ogv")
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return (".webm",) if b"webm" in data[:64] else (".mkv",)
    if data.startswith(b"fLaC"):
        return (".flac",)
    if data.startswith(b"ID3"):
        return (".mp3", ".aac", ".flac")
    if data[:1] == b"\xff" and data[1:2] and data[1] & 0xF6 == 0xF0:
        return (".aac",)
    if _is_mpeg_audio_frame(data):
        return (".mp3",)
    if data.startswith((b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3")):
        return (".mpg", ".mpeg")
    if data.startswith(b"FLV\x01"):
        return (".flv",)
    if data.startswith(b"\x00\x00\x01\x00"):
        return (".ico",)
    if _is_svg(data):
        return (".svg",)
    return ()


def prepare_media(filename: str, data: bytes) -> tuple[str, str]:
    """Check a media file and return a safe filename and its MIME type.

    The type comes from the content, never from the caller, so that a file's
    extension always matches what Anki clients will try to show or play. This
    identifies the format; it does not prove that the whole file is playable.
    """
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_MEDIA_BYTES:
        raise ValueError(f"The file exceeds the {MAX_MEDIA_BYTES // (1024 * 1024)} MB limit.")
    extensions = _detect_extensions(data)
    if not extensions:
        raise ValueError(
            "Unsupported media file. Use an image (PNG, JPEG, GIF, WebP, AVIF, SVG, ICO), "
            "audio (MP3, M4A, AAC, OGG, Opus, FLAC, WAV), or video (MP4, WebM, MKV, MOV, "
            "AVI, MPEG, OGV, 3GP, FLV) file."
        )

    name = re.sub(r"[\x00-\x1f\x7f]", "", filename).replace("\\", "/").rsplit("/", 1)[-1]
    name = name.strip().lstrip(".")
    path = PurePosixPath(name or "media")
    suffix = path.suffix.lower()
    if suffix in extensions:
        return path.name, _MIME_TYPES[suffix]
    stem = path.stem if suffix in _KNOWN_EXTENSIONS else path.name
    # ".png" on its own loses its dot above and is only an extension, not a name.
    if f".{stem.lower()}" in _KNOWN_EXTENSIONS:
        stem = "media"
    return f"{stem}{extensions[0]}", _MIME_TYPES[extensions[0]]


def served_type(filename: str) -> str | None:
    """The type of a file that a browser may show or play, from its name."""
    return _MIME_TYPES.get(PurePosixPath(filename).suffix.lower())


def field_text(filename: str, mime_type: str) -> str:
    """Return the text that shows or plays a stored file when placed in a note field."""
    # Anki strips double quotes and angle brackets from names. Apostrophes must stay as they
    # are: Anki percent-encodes the "#" of a numeric entity, which breaks the link.
    escaped = html.escape(filename, quote=False)
    if mime_type.startswith("image/"):
        return f'<img src="{escaped}">'
    return f"[sound:{escaped}]"
