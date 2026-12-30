from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from scheduler.factories import CoordinatorFactory, CourseFactory, UserFactory
from scheduler.models import Resource, Worksheet


@pytest.fixture(name="setup_worksheets")
def fixture_setup_worksheets(db, settings):  # pylint: disable=unused-argument
    """Create a course, coordinator and non-coordinator with isolated file storage."""
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }
    settings.MEDIA_URL = "/media/"

    # Fail before uploading if either field is still configured to use S3.
    for field_name in ("worksheet_file", "solution_file"):
        assert isinstance(
            Worksheet._meta.get_field(field_name).storage, InMemoryStorage
        )

    course = CourseFactory.create(is_restricted=False)
    coordinator_user, viewer = UserFactory.create_batch(2)
    CoordinatorFactory.create(user=coordinator_user, course=course)
    return coordinator_user, viewer, course


def resource_url(course):
    """Returns a resource url"""
    return f"/api/resources/{course.pk}/resources/"


def upload_data(now, publish_at="", unpublish_at=""):
    """Use the same nested multipart keys as ResourceTable.tsx."""
    return {
        "weekNum": "1",
        "date": now.date().isoformat(),
        "topics": "Test scheduled worksheets",
        "publishAt": publish_at,
        "unpublishAt": unpublish_at,
        "worksheets[0][id]": "null",
        "worksheets[0][resource]": "null",
        "worksheets[0][name]": "Worksheet 1",
        "worksheets[0][worksheetFile]": SimpleUploadedFile(
            "worksheet.pdf", b"%PDF-1.4\nTest worksheet\n", "application/pdf"
        ),
        "worksheets[0][solutionFile]": SimpleUploadedFile(
            "solution.pdf", b"%PDF-1.4\nTest solution\n", "application/pdf"
        ),
    }


def upload_worksheet(client, course, user, now, publish_at="", unpublish_at=""):
    """Simulates worksheet upload"""
    client.force_login(user)
    with patch("django.utils.timezone.now", return_value=now):
        return client.post(
            resource_url(course), data=upload_data(now, publish_at, unpublish_at)
        )


def visible_worksheets(client, course, user, when):
    """Returns visible worksheets"""
    client.force_login(user)
    with patch("django.utils.timezone.now", return_value=when):
        response = client.get(resource_url(course))
    assert response.status_code == 200, response.content
    return [
        worksheet for resource in response.data for worksheet in resource["worksheets"]
    ]


def update_schedule(client, course, coordinator_user, worksheet, now, release):
    """Send the same multipart PUT format used by the resource editor."""
    resource = worksheet.resource
    data = {
        "id": str(resource.pk),
        "weekNum": str(resource.week_num),
        "date": resource.date.isoformat(),
        "topics": resource.topics,
        "publishAt": release.isoformat(),
        "worksheets[0][id]": str(worksheet.pk),
        "worksheets[0][resource]": str(resource.pk),
        "worksheets[0][name]": worksheet.name,
        "worksheets[0][worksheetFile]": worksheet.worksheet_file.url,
        "worksheets[0][solutionFile]": worksheet.solution_file.url,
    }
    client.force_login(coordinator_user)
    with patch("django.utils.timezone.now", return_value=now):
        return client.put(
            resource_url(course),
            data=encode_multipart(BOUNDARY, data),
            content_type=MULTIPART_CONTENT,
        )


@pytest.mark.django_db
def test_post_now_is_visible_immediately(setup_worksheets, client):
    """
    Given a coordinator uploading a worksheet with Post now,
    When the resource is saved,
    Then the worksheet is immediately visible to a non-coordinator.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    response = upload_worksheet(client, course, coordinator_user, now)
    assert response.status_code == 200, response.content

    worksheet = Worksheet.objects.get(resource__course=course)
    assert worksheet.start_time == now
    assert worksheet.worksheet_file.storage.exists(worksheet.worksheet_file.name)
    assert worksheet.solution_file.storage.exists(worksheet.solution_file.name)

    visible = visible_worksheets(client, course, viewer, now)
    assert [item["id"] for item in visible] == [worksheet.pk]
    assert visible[0]["worksheet_file"] == worksheet.worksheet_file.url
    assert visible[0]["solution_file"] == worksheet.solution_file.url


@pytest.mark.django_db
def test_scheduled_upload_hidden_until_release(setup_worksheets, client):
    """
    Given a worksheet scheduled for a future time,
    When a non-coordinator requests resources before and at that time,
    Then the worksheet is returned only at or after the release time.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    response = upload_worksheet(
        client, course, coordinator_user, now, release.isoformat()
    )
    assert response.status_code == 200, response.content

    worksheet = Worksheet.objects.get(resource__course=course)
    assert worksheet.start_time == release
    assert visible_worksheets(client, course, viewer, now) == []
    assert (
        visible_worksheets(client, course, viewer, release - timedelta(seconds=1)) == []
    )
    assert [
        item["id"] for item in visible_worksheets(client, course, viewer, release)
    ] == [worksheet.pk]


@pytest.mark.django_db
def test_coordinator_can_see_scheduled_worksheet(setup_worksheets, client):
    """
    Given a worksheet scheduled for later,
    When the coordinator requests resources before release,
    Then the coordinator can see it but a non-coordinator cannot.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    response = upload_worksheet(
        client, course, coordinator_user, now, release.isoformat()
    )
    assert response.status_code == 200, response.content

    worksheet = Worksheet.objects.get(resource__course=course)
    visible = visible_worksheets(client, course, coordinator_user, now)
    assert [item["id"] for item in visible] == [worksheet.pk]
    # the coordinator's scheduled view needs the publication time
    assert parse_datetime(visible[0]["start_time"]) == release
    assert visible_worksheets(client, course, viewer, now) == []


@pytest.mark.django_db
def test_expired_worksheet_hidden_from_viewer(setup_worksheets, client):
    """
    Given a worksheet with an end time,
    When that time arrives,
    Then non-coordinators no longer receive it but coordinators still do.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    end = release + timedelta(hours=1)
    response = upload_worksheet(
        client, course, coordinator_user, now, release.isoformat(), end.isoformat()
    )
    assert response.status_code == 200, response.content

    worksheet = Worksheet.objects.get(resource__course=course)
    assert worksheet.end_time == end
    assert (
        len(visible_worksheets(client, course, viewer, end - timedelta(seconds=1))) == 1
    )
    assert visible_worksheets(client, course, viewer, end) == []
    assert len(visible_worksheets(client, course, coordinator_user, end)) == 1


@pytest.mark.django_db
def test_invalid_publication_time_rejected_before_save(setup_worksheets, client):
    """
    Given an invalid publication time,
    When the coordinator attempts to save,
    Then the endpoint returns 400 without creating a resource or worksheet.
    """
    coordinator_user, _, course = setup_worksheets
    response = upload_worksheet(
        client, course, coordinator_user, timezone.now(), "not-a-date"
    )
    assert response.status_code == 400, response.content
    assert "publishAt" in response.json()
    assert not Resource.objects.filter(course=course).exists()
    assert not Worksheet.objects.filter(resource__course=course).exists()


@pytest.mark.django_db
def test_end_time_before_release_rejected_before_save(setup_worksheets, client):
    """
    Given an end time earlier than the publication time,
    When the coordinator attempts to save,
    Then the endpoint returns 400 without creating a resource.
    """
    coordinator_user, _, course = setup_worksheets
    now = timezone.now()
    response = upload_worksheet(
        client,
        course,
        coordinator_user,
        now,
        (now + timedelta(hours=1)).isoformat(),
        now.isoformat(),
    )
    assert response.status_code == 400, response.content
    assert "unpublishAt" in response.json()
    assert not Resource.objects.filter(course=course).exists()


@pytest.mark.django_db
def test_non_coordinator_cannot_upload(setup_worksheets, client):
    """
    Given a user who is not a coordinator,
    When they attempt to schedule a worksheet,
    Then the endpoint returns 403 and no resource is created.
    """
    _, viewer, course = setup_worksheets
    now = timezone.now()
    response = upload_worksheet(
        client, course, viewer, now, (now + timedelta(hours=1)).isoformat()
    )
    assert response.status_code == 403, response.content
    assert not Resource.objects.filter(course=course).exists()


@pytest.mark.django_db
def test_update_can_reschedule_unreleased_worksheet(setup_worksheets, client):
    """
    Given a worksheet that has not been published,
    When a coordinator changes its schedule,
    Then the worksheet becomes visible at the new publication time instead.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    response = upload_worksheet(
        client, course, coordinator_user, now, release.isoformat()
    )
    assert response.status_code == 200, response.content
    worksheet = Worksheet.objects.get(resource__course=course)

    new_release = release + timedelta(hours=2)
    response = update_schedule(
        client, course, coordinator_user, worksheet, now, new_release
    )
    assert response.status_code == 200, response.content
    worksheet.refresh_from_db()
    assert worksheet.start_time == new_release
    assert visible_worksheets(client, course, viewer, release) == []
    assert len(visible_worksheets(client, course, viewer, new_release)) == 1


@pytest.mark.django_db
def test_update_preserves_already_published_worksheet(setup_worksheets, client):
    """
    Given a worksheet that has already been published,
    When a coordinator saves the resource with a future publication time,
    Then the existing worksheet keeps its original time and remains visible.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    response = upload_worksheet(client, course, coordinator_user, now)
    assert response.status_code == 200, response.content
    worksheet = Worksheet.objects.get(resource__course=course)

    later = now + timedelta(minutes=1)
    response = update_schedule(
        client, course, coordinator_user, worksheet, later, later + timedelta(hours=1)
    )
    assert response.status_code == 200, response.content
    worksheet.refresh_from_db()
    assert worksheet.start_time == now
    assert [
        item["id"] for item in visible_worksheets(client, course, viewer, later)
    ] == [worksheet.pk]
