"""Publish immutable RAG index generations under a persistent directory."""
import os
import re
import tempfile
from pathlib import Path

_GENERATION = re.compile(r"[0-9a-f]{32}")


def resolve_index(root):
    root = Path(root)
    try:
        generation = (root / "CURRENT").read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return root, "legacy"
    if not _GENERATION.fullmatch(generation):
        raise ValueError("Invalid RAG index generation")
    path = root / "generations" / generation
    if not (path / "rag_manifest.json").is_file():
        raise FileNotFoundError("Published RAG index manifest is missing")
    return path, generation


def publish_index(root, generation):
    root = Path(root)
    if not _GENERATION.fullmatch(generation):
        raise ValueError("Invalid RAG index generation")
    if not (root / "generations" / generation / "rag_manifest.json").is_file():
        raise FileNotFoundError("Cannot publish an incomplete RAG index")
    root.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".CURRENT-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(generation + chr(10))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, root / "CURRENT")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
