import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from scheduler.factories import (
    CoordinatorFactory,
    CourseFactory,
    MentorFactory,
    UserFactory,
)

URL = "/api/public/profiles/"


@pytest.fixture
def client():
    # not logged in: the website calls this endpoint without a session
    return APIClient()


@pytest.mark.django_db
def test_lists_current_mentors_without_login(client):
    course = CourseFactory.create(name="CS61A")
    user = UserFactory.create(
        first_name="Ada", last_name="Lovelace", pronouns="she/her", bio="Hi!"
    )
    MentorFactory.create(user=user, course=course)

    response = client.get(URL)

    assert response.status_code == 200
    assert response["Access-Control-Allow-Origin"] == "*"
    assert response.json() == [
        {
            "name": "Ada Lovelace",
            "pronouns": "she/her",
            "details": "Hi!",
            "imgUrl": "",
            "courses": {"cs61a": "Mentor"},
        }
    ]


@pytest.mark.django_db
def test_never_includes_email(client):
    MentorFactory.create(course=CourseFactory.create())

    entry = client.get(URL).json()[0]

    assert set(entry) == {"name", "pronouns", "details", "imgUrl", "courses"}


@pytest.mark.django_db
def test_groups_courses_and_prefers_coordinator_role(client):
    cs61a = CourseFactory.create(name="CS61A")
    cs70 = CourseFactory.create(name="CS70")
    user = UserFactory.create()
    # two sections in the same course give two mentor profiles
    MentorFactory.create(user=user, course=cs61a)
    MentorFactory.create(user=user, course=cs61a)
    MentorFactory.create(user=user, course=cs70)
    CoordinatorFactory.create(user=user, course=cs70)

    entries = client.get(URL).json()

    assert len(entries) == 1
    assert entries[0]["courses"] == {"cs61a": "Mentor", "cs70": "Coordinator"}


@pytest.mark.django_db
def test_skips_past_courses(client):
    old_course = CourseFactory.create()
    old_course.valid_until = timezone.now().date() - datetime.timedelta(days=1)
    # save() would run course validation, which this past date fails on purpose
    type(old_course).objects.filter(pk=old_course.pk).update(
        valid_until=old_course.valid_until
    )
    MentorFactory.create(course=old_course)

    assert client.get(URL).json() == []
