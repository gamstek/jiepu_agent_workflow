"""Project filesystem locations out of model inputs before budgeting and hashing."""
from pathlib import PurePath
import re


# Recognise paths from archived runs even when replaying on another OS.
_ABSOLUTE = re.compile(r"(?i)(?:file:/+|[a-z]:[\\/]|\\\\|/)")
_DIGEST = re.compile(r"[a-fA-F0-9]{64}")
# Quoted filenames in tool errors can contain spaces. For unquoted Unix
# locations require another component, to leave '/' in m/z and ratios alone.
_IN_TEXT = re.compile(
    r"""(?ix)
    (?P<q>["'\x60])(?P<quoted>(?:file:/+|[a-z]:[\\/]|\\\\|/)[^"'\x60\r\n]+)(?P=q)
    |(?P<plain>
        (?:(?<![^\s=（(：,，;；])(?:file:/+|[a-z]:[\\/]|\\\\|/{1,2}[\w.-]+/)
           |(?<=:)(?:file:/+|[a-z]:[\\/]|\\\\|/[\w.-]+/))
        (?:[^\s"'<>，。；,;）)]|[ ](?=[\w.-]+[\\/]))+
    )
    """
)


def _short_name(path, digest=None):
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if not name or name.endswith(":"):
        name = "local"
    if isinstance(digest, str) and _DIGEST.fullmatch(digest):
        name += "#" + digest[:12].lower()
    return name


def _embedded(match):
    quote = match["q"] or ""
    return quote + _short_name(match["quoted"] or match["plain"]) + quote


def model_view(value, *, digest=None):
    """Copy only modified containers. The input and the local audit stay intact."""
    if isinstance(value, PurePath):
        value = str(value)
    if isinstance(value, str):
        if "/" not in value and "\\" not in value:
            return value
        if _ABSOLUTE.match(value) and "\n" not in value:
            return _short_name(value, digest)
        return _IN_TEXT.sub(_embedded, value)
    if isinstance(value, dict):
        result = value
        for key, item in value.items():
            sha = (value.get("source_sha256") if key == "source_path" else
                   value.get("sha256") if key == "path" else None)
            child = model_view(item, digest=sha)
            # A provenance map may itself be keyed by filename. Keep entries
            # distinct if two roots contain the same basename.
            shown = key
            if isinstance(key, str) and ("/" in key or "\\" in key):
                shown = model_view(key)
            if child is not item or shown != key:
                if result is value:
                    result = value.copy()
                if shown != key:
                    del result[key]
                    name, n = shown, 1
                    while shown in result:
                        n += 1
                        shown = f"{name}#{n}"
                result[shown] = child
        return result
    if isinstance(value, (tuple, list)):
        result = value
        for index, item in enumerate(value):
            child = model_view(item)
            if child is not item:
                if result is value:
                    result = list(value)
                result[index] = child
        return tuple(result) if result is not value and isinstance(value, tuple) else result
    return value
