"""Stage 5 security acceptance: storage_key path traversal is rejected."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.storage import BlobStore, StorageError, validate_storage_key


@pytest.mark.parametrize(
    "key",
    [
        "../outside.png",
        "a/../../outside.png",
        "/absolute.png",
        "a//b.png",
        "a/./b.png",
        "a\\b.png",
        "a\x00b.png",
        "",
    ],
)
def test_storage_key_rejects_unsafe_paths(tmp_path: Path, key: str) -> None:
    with pytest.raises(StorageError):
        validate_storage_key(key)
    with pytest.raises(StorageError):
        BlobStore(tmp_path).resolve(key)


def test_storage_key_accepts_relative_blob(tmp_path: Path) -> None:
    key = "blobs/aa/" + "a" * 64 + ".png"
    assert validate_storage_key(key) == key
    assert BlobStore(tmp_path).resolve(key) == (tmp_path / key).resolve()
