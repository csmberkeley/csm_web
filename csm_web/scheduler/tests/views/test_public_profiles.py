from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from scheduler.factories import CourseFactory, MentorFactory, UserFactory
from scheduler.models import Course

# imported here, not on the first request: the limiter keeps the clock it loads with, and
# that could be another test's frozen one
from scheduler.views.public import PublicProfilesThrottle


@pytest.fixture(name="client")
def fixture_client():
    """A client that isn't logged in, like a visitor to the CSM website."""
    return APIClient()


@pytest.fixture(autouse=True)
def fixture_reset_rate_limit():
    """Start each test with no requests counted towards the rate limit."""
    PublicProfilesThrottle.cache.clear()


def get_profiles(client):
    """Fetch the public profiles, checking the request succeeded."""
    response = client.get(reverse("public_profiles"))
    assert response.status_code == 200
    return response


@pytest.mark.django_db
def test_lists_mentors_with_a_bio_without_logging_in(client):
    """A mentor with a bio is listed in the format the website expects."""
    course = CourseFactory.create(name="CS61A")
    user = UserFactory.create(
        first_name="Ada", last_name="Lovelace", pronouns="She/her", bio="Hi!"
    )
    MentorFactory.create(user=user, course=course)

    response = get_profiles(client)

    assert response.json() == [
        {
            "name": "Ada Lovelace",
            "pronouns": "She/her",
            "details": "Hi!",
            "imgUrl": "",
            "courses": {"cs61a": "Mentor"},
        }
    ]
    # the CSM website reads this from another domain
    assert response["Access-Control-Allow-Origin"] == "*"


@pytest.mark.django_db
def test_shares_nothing_private(client):
    """Only public fields are shared; never an email."""
    user = UserFactory.create(bio="Hi!")
    MentorFactory.create(user=user)

    profile = get_profiles(client).json()[0]

    assert set(profile) == {"name", "pronouns", "details", "imgUrl", "courses"}
    assert user.email not in str(profile)


@pytest.mark.django_db
def test_limits_requests_per_visitor(client):
    """Each visitor gets 60 requests a minute, and can't dodge it with a fake address."""
    url = reverse("public_profiles")
    # Heroku's router adds the visitor's real address last
    for i in range(60):
        response = client.get(url, HTTP_X_FORWARDED_FOR=f"10.0.0.{i}, 203.0.113.1")
        assert response.status_code == 200

    response = client.get(url, HTTP_X_FORWARDED_FOR="10.0.0.99, 203.0.113.1")
    assert response.status_code == 429
    assert "Retry-After" in response

    # other visitors aren't affected
    response = client.get(url, HTTP_X_FORWARDED_FOR="203.0.113.2")
    assert response.status_code == 200


@pytest.mark.django_db
def test_leaves_out_empty_profiles_students_and_past_courses(client):
    """Only mentors in current courses who filled in their profile are listed."""
    # a mentor who hasn't filled in their profile
    MentorFactory.create(user=UserFactory.create())
    # someone with a bio who isn't a mentor, such as a student
    UserFactory.create(bio="Student bio")
    # a mentor in a course that has ended
    past_course = CourseFactory.create()
    # update() skips the date checks that saving a course runs
    Course.objects.filter(pk=past_course.pk).update(
        valid_until=timezone.now().date() - timedelta(days=1)
    )
    MentorFactory.create(user=UserFactory.create(bio="Old bio"), course=past_course)

    assert get_profiles(client).json() == []


@pytest.mark.django_db
def test_lists_a_mentor_once_with_all_their_courses(client):
    """Several mentor profiles for one person become one entry."""
    user = UserFactory.create(bio="Hi!")
    course_a = CourseFactory.create(name="CS70")
    course_b = CourseFactory.create(name="CSM66")
    # one profile per section mentored
    MentorFactory.create(user=user, course=course_a)
    MentorFactory.create(user=user, course=course_a)
    MentorFactory.create(user=user, course=course_b)

    profiles = get_profiles(client).json()

    assert len(profiles) == 1
    assert profiles[0]["courses"] == {"cs70": "Mentor", "csm66": "Mentor"}


@pytest.mark.django_db
def test_photo_links_are_absolute(client, settings, tmp_path):
    """Photo links include the domain, so they load on the website."""
    settings.MEDIA_ROOT = tmp_path
    user = UserFactory.create(profile_photo="profile_photos/photo.png")
    MentorFactory.create(user=user)

    photo_url = get_profiles(client).json()[0]["imgUrl"]

    # the website is on another domain, so a link like /media/... wouldn't load there
    assert photo_url.startswith("http")
    assert photo_url.endswith("/profile_photos/photo.png")


@pytest.mark.django_db
def test_shows_each_course_title(client):
    """A mentor's title in each course is shown, and no title shows as Mentor."""
    user = UserFactory.create(bio="Hi!")
    MentorFactory.create(
        user=user, course=CourseFactory.create(name="CS61A"), title="SENIOR"
    )
    MentorFactory.create(user=user, course=CourseFactory.create(name="CS61B"))

    courses = get_profiles(client).json()[0]["courses"]

    assert courses == {"cs61a": "Senior Mentor", "cs61b": "Mentor"}


@pytest.mark.django_db
def test_uses_the_title_from_any_section_profile(client):
    """With a profile per section, the title comes from whichever one has it."""
    user = UserFactory.create(bio="Hi!")
    course = CourseFactory.create(name="CS70")
    MentorFactory.create(user=user, course=course)
    MentorFactory.create(user=user, course=course, title="ASSOCIATE")

    courses = get_profiles(client).json()[0]["courses"]

    assert courses == {"cs70": "Associate Mentor"}


@pytest.mark.django_db
def test_admin_can_set_titles_in_bulk():
    """The mentor admin page's actions set and clear titles."""
    admin_user = UserFactory.create(is_staff=True, is_superuser=True)
    mentors = MentorFactory.create_batch(2)
    admin_client = APIClient()
    admin_client.force_login(admin_user)
    url = reverse("admin:scheduler_mentor_changelist")

    for action, expected in (
        ("set_title_junior", "JUNIOR"),
        ("set_title_associate", "ASSOCIATE"),
        ("set_title_senior", "SENIOR"),
        ("clear_title", ""),
    ):
        response = admin_client.post(
            url,
            {"action": action, "_selected_action": [m.pk for m in mentors]},
        )
        assert response.status_code == 302
        for mentor in mentors:
            mentor.refresh_from_db()
            assert mentor.title == expected
