"""Publish immutable RAG index generations under a persistent directory."""
import os
import json
import re
import tempfile
from pathlib import Path

_GENERATION = re.compile(r"[0-9a-f]{32}")


def generation_path(root, generation):
    if not _GENERATION.fullmatch(generation):
        raise ValueError("Invalid RAG index generation")
    return Path(root) / "generations" / generation


def read_index_manifest(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "rag_manifest.json").read_text(encoding="utf-8"))
    required = ("embedding_model", "document_prefix", "query_prefix", "collection")
    if not isinstance(manifest, dict) or any(
        not isinstance(manifest.get(key), str) or not manifest[key].strip() for key in required
    ):
        raise ValueError("Invalid RAG index manifest")
    if type(manifest.get("vectors")) is not int or manifest["vectors"] <= 0:
        raise ValueError("Invalid RAG vector count")
    database = directory / "chroma.sqlite3"
    if not database.is_file() or database.stat().st_size == 0:
        raise ValueError("Chroma database is missing or empty")
    return manifest


def resolve_index(root):
    root = Path(root)
    try:
        generation = (root / "CURRENT").read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return root, "legacy"
    if not _GENERATION.fullmatch(generation):
        raise ValueError("Invalid RAG index generation")
    path = generation_path(root, generation)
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
