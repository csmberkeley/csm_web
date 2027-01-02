"""Tests for the mentor profiles included with sections."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from scheduler.factories import (
    CourseFactory,
    MentorFactory,
    SectionFactory,
    StudentFactory,
    UserFactory,
)


@pytest.fixture(name="section")
def fixture_section():
    """A section whose mentor has filled in their profile."""
    user = UserFactory.create(
        pronouns="She/her", bio="Hi!", profile_photo="profile_photos/photo.jpg"
    )
    mentor = MentorFactory.create(
        user=user, course=CourseFactory.create(is_restricted=False)
    )
    return SectionFactory.create(mentor=mentor)


def assert_has_profile(mentor):
    """Check that a mentor in a response has the profile from the section fixture."""
    assert mentor["pronouns"] == "She/her"
    assert mentor["bio"] == "Hi!"
    assert mentor["profilePhoto"].endswith("profile_photos/photo.jpg")


@pytest.mark.django_db
def test_course_sections_include_mentor_profiles(section):
    """Students browsing sections see mentors' profiles, but still not their emails."""
    client = APIClient()
    client.force_login(UserFactory.create())

    response = client.get(
        reverse("course-sections", kwargs={"pk": section.mentor.course.pk})
    )

    assert response.status_code == 200
    ((listed,),) = response.json()["sections"].values()
    assert_has_profile(listed["mentor"])
    assert listed["mentor"]["email"] is None


@pytest.mark.django_db
def test_own_section_includes_mentor_profile(section):
    """A student sees their mentor's profile on their section."""
    student = StudentFactory.create(section=section, course=section.mentor.course)
    client = APIClient()
    client.force_login(student.user)

    response = client.get(reverse("section-detail", kwargs={"pk": section.pk}))

    assert response.status_code == 200
    assert_has_profile(response.json()["mentor"])
