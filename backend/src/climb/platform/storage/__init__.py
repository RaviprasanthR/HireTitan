"""File storage port and the local volume adapter."""

from climb.platform.storage.local import LocalFileStorage
from climb.platform.storage.port import FileStoragePort

__all__ = ["FileStoragePort", "LocalFileStorage"]
