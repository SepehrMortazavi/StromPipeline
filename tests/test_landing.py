from datetime import UTC, datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from strompipeline.landing import Landing, landing_key, open_landing

EARLY = landing_key("price", "2026-12-01", "2026-12-03", datetime(2026, 12, 4, 6, tzinfo=UTC))
LATE = landing_key("price", "2026-11-01", "2026-11-03", datetime(2026, 12, 5, 6, tzinfo=UTC))


def check(landing: Landing) -> None:
    landing.write(LATE, b"late")
    landing.write(EARLY, b"early")
    landing.write(EARLY.replace("price", "power"), b"other source")
    files = landing.files("price")
    # The order of loading is the order of fetching, not the order of the data.
    assert [landing.read(file.key) for file in files] == [b"early", b"late"]


def test_local_folder(tmp_path: Path) -> None:
    check(open_landing(str(tmp_path)))


@mock_aws
def test_s3_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-central-1")
    boto3.client("s3").create_bucket(
        Bucket="data", CreateBucketConfiguration={"LocationConstraint": "eu-central-1"}
    )
    landing = open_landing("s3://data/landing")
    check(landing)
    assert landing.files("price")[0].uri == f"s3://data/landing/{EARLY}"


def test_unknown_location() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        open_landing("ftp://server/data")
