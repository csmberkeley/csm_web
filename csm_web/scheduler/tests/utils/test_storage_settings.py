import os
import subprocess
import sys
from urllib.parse import parse_qs, urlparse

import pytest
from django.conf import settings

SCRIPT = """
import django
django.setup()
from django.core.files.storage import default_storage
url = default_storage.url("resources/CS61A/solution.pdf")
print(default_storage.__class__.__name__)
print(url)
"""


def load_storage(**env):
    """Load the settings in a fresh process, and return the storage name and a file URL."""
    base_env = {
        key: value for key, value in os.environ.items() if not key.startswith("AWS_")
    }
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=settings.BASE_DIR,
        env={
            **base_env,
            "DJANGO_SETTINGS_MODULE": "csm_web.settings",
            "SECRET_KEY": "test",
            # required by the deployed settings; never connected to
            "DATABASE_URL": "postgres://localhost/unused",
            **env,
        },
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip().splitlines()[-2:]


@pytest.mark.parametrize("django_env", ["prod", "staging", "dev"])
def test_s3_links_are_signed_and_expire(django_env):
    """
    Given a configured bucket,
    When a link to a file is generated,
    Then it is signed and expires after an hour.
    """
    storage, url = load_storage(
        DJANGO_ENV=django_env,
        AWS_ACCESS_KEY_ID="test-key",
        AWS_SECRET_ACCESS_KEY="test-secret",
        AWS_STORAGE_BUCKET_NAME="test-bucket",
        AWS_S3_REGION_NAME="us-west-1",
    )
    assert storage == "S3Storage"
    query = parse_qs(urlparse(url).query)
    assert query["X-Amz-Expires"] == ["3600"]
    assert query["X-Amz-Signature"]
    assert "test-secret" not in url


def test_development_defaults_to_local_files():
    """
    Given a development environment without a bucket,
    When a link to a file is generated,
    Then it points to the local media directory.
    """
    storage, url = load_storage(DJANGO_ENV="dev")
    assert storage == "FileSystemStorage"
    assert url == "/media/resources/CS61A/solution.pdf"
