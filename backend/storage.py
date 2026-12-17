"""Canonical JSON for AI records and immutable download identity for the Rust queue."""

import json
import os


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def signature(item: dict) -> str:
    # The URL has already been canonicalized by the platform adapter. Keep case
    # for IDs, but treat Windows path spelling variants as the same destination.
    return encode(
        [
            item["url"],
            item["index"],
            item["format"],
            item["quality"],
            os.path.normcase(os.path.normpath(item["directory"])),
            item["subtitles"],
            item["cover"],
            item.get("translation"),
        ]
    )
