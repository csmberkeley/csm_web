"""Tests for the size limits on profile photo uploads."""

from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http.multipartparser import MultiPartParser
from django.urls import reverse
from rest_framework.test import APIClient
from scheduler.factories import MentorFactory, UserFactory
from scheduler.views.user import (
    PROFILE_PHOTO_MAX_BYTES,
    PROFILE_PHOTO_MAX_REQUEST_BYTES,
)


@pytest.fixture(name="client")
def fixture_client():
    """A logged in mentor's client that checks CSRF tokens, like the live site does."""
    client = APIClient(enforce_csrf_checks=True)
    user = UserFactory.create()
    MentorFactory.create(user=user)
    client.force_login(user)
    client.cookies["csrftoken"] = "a" * 32
    client.credentials(HTTP_X_CSRFTOKEN="a" * 32)
    return client


def upload(client, size):
    """Upload a file of the given size as the profile photo."""
    photo = SimpleUploadedFile("photo.jpg", b"0" * size, content_type="image/jpeg")
    return client.post(reverse("userinfo_photo"), {"photo": photo}, format="multipart")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "size, is_read",
    [
        (PROFILE_PHOTO_MAX_REQUEST_BYTES, False),
        # only just over, so the request has to be read to measure the photo itself
        (PROFILE_PHOTO_MAX_BYTES + 1, True),
    ],
)
def test_rejects_large_photos(client, size, is_read):
    """Photos over the limit are rejected, without reading requests that are far over."""
    with patch.object(
        MultiPartParser, "parse", autospec=True, side_effect=MultiPartParser.parse
    ) as parse:
        response = upload(client, size)

    assert response.status_code == 400
    assert response.json() == {"detail": "Photo must be 5 MB or smaller."}
    assert parse.called == is_read


@pytest.mark.django_db
def test_photo_at_the_limit_is_not_too_large(client):
    """A file of exactly the maximum size gets past the size checks."""
    response = upload(client, PROFILE_PHOTO_MAX_BYTES)

    # it holds no image, so it fails the check that comes after the size
    assert response.status_code == 400
    assert response.json() == {"detail": "Photo must be a JPG or PNG."}
