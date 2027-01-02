"""Tests for who can edit a profile."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from scheduler.factories import (
    MentorFactory,
    SectionFactory,
    StudentFactory,
    UserFactory,
)


def login(user):
    """Get a client that is logged in as the user."""
    client = APIClient()
    client.force_login(user)
    return client


@pytest.mark.django_db
def test_mentors_can_edit_their_profile():
    """A mentor's changes are saved."""
    user = UserFactory.create()
    MentorFactory.create(user=user)

    response = login(user).patch(reverse("userinfo"), {"bio": "Hi!"}, format="json")

    assert response.status_code == 200
    assert response.json()["isMentor"] is True
    assert response.json()["bio"] == "Hi!"


@pytest.mark.django_db
def test_others_cannot_edit_a_profile():
    """Students can read their own info, but not change it or their photo."""
    section = SectionFactory.create(mentor=MentorFactory.create())
    user = StudentFactory.create(section=section, course=section.mentor.course).user
    client = login(user)
    name = user.first_name

    info = client.get(reverse("userinfo"))
    assert info.status_code == 200
    assert info.json()["isMentor"] is False

    changes = {"firstName": "New", "bio": "Hi!"}
    assert client.patch(reverse("userinfo"), changes, format="json").status_code == 403
    photo_url = reverse("userinfo_photo")
    assert client.post(photo_url, {}, format="multipart").status_code == 403
    assert client.delete(photo_url).status_code == 403

    user.refresh_from_db()
    assert (user.first_name, user.bio) == (name, "")
