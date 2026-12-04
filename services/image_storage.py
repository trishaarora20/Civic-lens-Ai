import logging
import re
import secrets
from pathlib import Path
from typing import Protocol

from flask import current_app


logger = logging.getLogger(__name__)
IMAGE_KEY_PATTERN = re.compile(r"[0-9a-f]{32}\.(?:jpg|png|webp)\Z")
IMAGE_EXTENSIONS = {"jpg", "png", "webp"}


class ImageStorageError(RuntimeError):
    pass


class ImageStorageNotConfigured(ImageStorageError):
    pass


def new_image_key(extension):
    if extension not in IMAGE_EXTENSIONS:
        raise ImageStorageError("Unsupported image extension.")
    return f"{secrets.token_hex(16)}.{extension}"


class ImageStorage(Protocol):
    def save(self, key: str, content: bytes) -> None:
        ...

    def read(self, key: str) -> bytes:
        ...

    def delete(self, key: str) -> None:
        ...


class LocalImageStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def save(self, key, content):
        if not isinstance(key, str) or not IMAGE_KEY_PATTERN.fullmatch(key):
            raise ImageStorageError("Unsupported image storage key.")

        path = self._path_for_key(key)
        created = False
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as image_file:
                created = True
                image_file.write(content)
        except OSError as error:
            if created:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logger.exception("Could not clean up an incomplete issue image.")
            raise ImageStorageError("Could not save the issue image.") from error

    def read(self, key):
        path = self._path_for_key(key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise
        except OSError as error:
            raise ImageStorageError("Could not read the issue image.") from error

    def delete(self, key):
        path = self._path_for_key(key)
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            raise ImageStorageError("Could not delete the issue image.") from error

    def _path_for_key(self, key):
        if not isinstance(key, str) or not IMAGE_KEY_PATTERN.fullmatch(key):
            raise FileNotFoundError
        path = self.root / key
        if path.parent.resolve() != self.root:
            raise FileNotFoundError
        return path


def get_image_storage():
    configured_storage = current_app.config.get("ISSUE_IMAGE_STORAGE")
    if configured_storage is not None:
        return configured_storage

    if current_app.config.get("ENV") == "production":
        raise ImageStorageNotConfigured(
            "A production issue image storage adapter has not been configured."
        )

    storage_path = current_app.config.get("ISSUE_IMAGE_STORAGE_PATH")
    if storage_path is None:
        storage_path = Path(current_app.instance_path) / "issue-images"
    return LocalImageStorage(storage_path)
