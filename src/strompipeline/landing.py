"""The landing zone keeps every API response unchanged, so any load can be repeated later."""

import gzip
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import boto3


@dataclass(frozen=True)
class LandingFile:
    source: str
    uri: str
    key: str


def landing_key(source: str, start: str, end: str, fetched_at: datetime) -> str:
    """Build a key that sorts by fetch time within one source."""
    return f"{source}/fetched={fetched_at:%Y%m%dT%H%M%S%fZ}/{start}.{end}.json.gz"


class Landing(Protocol):
    def write(self, key: str, payload: bytes) -> str: ...
    def read(self, key: str) -> bytes: ...
    def files(self, source: str) -> list[LandingFile]: ...


class LocalLanding:
    def __init__(self, root: Path) -> None:
        self._root = root

    def write(self, key: str, payload: bytes) -> str:
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(payload, mtime=0))
        return str(path)

    def read(self, key: str) -> bytes:
        return gzip.decompress((self._root / key).read_bytes())

    def files(self, source: str) -> list[LandingFile]:
        paths = sorted((self._root / source).glob("**/*.json.gz"))
        return [LandingFile(source, str(p), p.relative_to(self._root).as_posix()) for p in paths]


class S3Landing:
    def __init__(self, bucket: str, prefix: str) -> None:
        self._bucket = bucket
        self._prefix = f"{prefix.strip('/')}/" if prefix.strip("/") else ""
        self._s3 = boto3.client("s3")

    def _uri(self, key: str) -> str:
        return f"s3://{self._bucket}/{self._prefix}{key}"

    def write(self, key: str, payload: bytes) -> str:
        self._s3.put_object(
            Bucket=self._bucket,
            Key=self._prefix + key,
            Body=gzip.compress(payload, mtime=0),
            ContentType="application/gzip",
        )
        return self._uri(key)

    def read(self, key: str) -> bytes:
        response = self._s3.get_object(Bucket=self._bucket, Key=self._prefix + key)
        return gzip.decompress(response["Body"].read())

    def files(self, source: str) -> list[LandingFile]:
        pages = self._s3.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=f"{self._prefix}{source}/"
        )
        keys = sorted(
            item["Key"].removeprefix(self._prefix)
            for page in pages
            for item in page.get("Contents", [])
        )
        return [LandingFile(source, self._uri(key), key) for key in keys]


def open_landing(uri: str) -> Landing:
    parsed = urlparse(uri)
    if parsed.scheme == "s3":
        return S3Landing(parsed.netloc, parsed.path)
    if parsed.scheme:
        raise ValueError(f"unsupported landing location: {uri}")
    return LocalLanding(Path(uri))
