"""Storage adapters for controlled asset access."""

from deepinvestigator.storage.config import create_document_storage
from deepinvestigator.storage.models import DocumentStorage

__all__ = ["DocumentStorage", "create_document_storage"]
