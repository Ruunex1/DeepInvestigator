"""Explicitly run read-only S3 document-storage checks against one configured prefix."""

from __future__ import annotations

import argparse

from deepinvestigator.storage.s3_documents import S3DocumentStorage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--prefix", default="documents/manuals/")
    parser.add_argument("--region", default="eu-north-1")
    parser.add_argument("--key", help="Optional relative PDF key to check and read.")
    parser.add_argument(
        "--confirm-live-aws",
        action="store_true",
        help="Required acknowledgement before any AWS request is made.",
    )
    arguments = parser.parse_args()
    if not arguments.confirm_live_aws:
        parser.error("Refusing live AWS access: pass --confirm-live-aws to continue.")

    storage = S3DocumentStorage(
        bucket=arguments.bucket,
        prefix=arguments.prefix,
        region_name=arguments.region,
    )
    documents = storage.list_documents()
    key = arguments.key or documents[0].key
    if not storage.exists(key):
        parser.error(f"S3 document does not exist: {key}")
    document = storage.read_document(key)
    print(f"listed_documents={len(documents)}")
    print(f"read_key={document.document.key}")
    print(f"read_bytes={len(document.content)}")
    print(f"source={document.document.source_reference}")


if __name__ == "__main__":
    main()
