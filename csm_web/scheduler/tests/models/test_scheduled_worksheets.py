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


def upload_data(now, publish_at="", unpublish_at="", solution_publish_at=""):
    """Use the same nested multipart keys as ResourceTable.tsx."""
    return {
        "weekNum": "1",
        "date": now.date().isoformat(),
        "topics": "Test scheduled worksheets",
        "worksheets[0][id]": "null",
        "worksheets[0][resource]": "null",
        "worksheets[0][name]": "Worksheet 1",
        "worksheets[0][startTime]": publish_at,
        "worksheets[0][solutionStartTime]": solution_publish_at,
        "worksheets[0][endTime]": unpublish_at,
        "worksheets[0][worksheetFile]": SimpleUploadedFile(
            "worksheet.pdf", b"%PDF-1.4\nTest worksheet\n", "application/pdf"
        ),
        "worksheets[0][solutionFile]": SimpleUploadedFile(
            "solution.pdf", b"%PDF-1.4\nTest solution\n", "application/pdf"
        ),
    }


def upload_worksheet(client, course, user, now, *times):
    """Simulates worksheet upload"""
    client.force_login(user)
    with patch("django.utils.timezone.now", return_value=now):
        return client.post(resource_url(course), data=upload_data(now, *times))


def visible_worksheets(client, course, user, when):
    """Returns visible worksheets"""
    client.force_login(user)
    with patch("django.utils.timezone.now", return_value=when):
        response = client.get(resource_url(course))
    assert response.status_code == 200, response.content
    return [
        worksheet for resource in response.data for worksheet in resource["worksheets"]
    ]


def update_worksheet(client, course, coordinator_user, worksheet, now, **fields):
    """Send the same multipart PUT format used by the resource editor."""
    resource = worksheet.resource
    data = {
        "id": str(resource.pk),
        "weekNum": str(resource.week_num),
        "date": resource.date.isoformat(),
        "topics": resource.topics,
        "worksheets[0][id]": str(worksheet.pk),
        "worksheets[0][resource]": str(resource.pk),
        "worksheets[0][name]": worksheet.name,
        "worksheets[0][worksheetFile]": worksheet.worksheet_file.url,
        "worksheets[0][solutionFile]": (
            worksheet.solution_file.url if worksheet.solution_file else "null"
        ),
        **{f"worksheets[0][{key}]": value for key, value in fields.items()},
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
    assert "schedule" in response.json()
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
    assert "schedule" in response.json()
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
    response = update_worksheet(
        client,
        course,
        coordinator_user,
        worksheet,
        now,
        startTime=new_release.isoformat(),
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
    When a coordinator saves the resource without scheduling the worksheet,
    Then the existing worksheet keeps its original time and remains visible.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    response = upload_worksheet(client, course, coordinator_user, now)
    assert response.status_code == 200, response.content
    worksheet = Worksheet.objects.get(resource__course=course)

    later = now + timedelta(minutes=1)
    response = update_worksheet(
        client, course, coordinator_user, worksheet, later, startTime="null"
    )
    assert response.status_code == 200, response.content
    worksheet.refresh_from_db()
    assert worksheet.start_time == now
    assert [
        item["id"] for item in visible_worksheets(client, course, viewer, later)
    ] == [worksheet.pk]


@pytest.mark.django_db
def test_removing_schedule_publishes_worksheet(setup_worksheets, client):
    """
    Given a worksheet that has not been published,
    When a coordinator removes its schedule,
    Then the worksheet is published immediately.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    upload_worksheet(client, course, coordinator_user, now, release.isoformat())
    worksheet = Worksheet.objects.get(resource__course=course)

    response = update_worksheet(
        client, course, coordinator_user, worksheet, now, startTime="null"
    )
    assert response.status_code == 200, response.content
    assert len(visible_worksheets(client, course, viewer, now)) == 1


@pytest.mark.django_db
def test_times_that_are_not_sent_stay_unchanged(setup_worksheets, client):
    """
    Given a scheduled worksheet and solution,
    When a coordinator saves the resource without sending any times,
    Then the schedule does not change.
    """
    coordinator_user, _, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    solution_release = now + timedelta(hours=2)
    upload_worksheet(
        client,
        course,
        coordinator_user,
        now,
        release.isoformat(),
        "",
        solution_release.isoformat(),
    )
    worksheet = Worksheet.objects.get(resource__course=course)

    response = update_worksheet(client, course, coordinator_user, worksheet, now)
    assert response.status_code == 200, response.content
    worksheet.refresh_from_db()
    assert worksheet.start_time == release
    assert worksheet.solution_start_time == solution_release


@pytest.mark.django_db
def test_solution_hidden_until_its_own_release(setup_worksheets, client):
    """
    Given a published worksheet with a solution scheduled for later,
    When a non-coordinator requests resources,
    Then the worksheet is returned without the solution or its time until then.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    response = upload_worksheet(
        client, course, coordinator_user, now, "", "", release.isoformat()
    )
    assert response.status_code == 200, response.content

    before = release - timedelta(seconds=1)
    (hidden,) = visible_worksheets(client, course, viewer, before)
    assert hidden["worksheet_file"]
    assert hidden["solution_file"] is None
    assert hidden["solution_start_time"] is None

    (preview,) = visible_worksheets(client, course, coordinator_user, before)
    assert preview["solution_file"]
    assert parse_datetime(preview["solution_start_time"]) == release

    (visible,) = visible_worksheets(client, course, viewer, release)
    assert visible["solution_file"]


@pytest.mark.django_db
def test_solution_can_be_scheduled_after_worksheet_is_published(
    setup_worksheets, client
):
    """
    Given a published worksheet without a solution,
    When a coordinator adds a solution scheduled for later,
    Then the worksheet stays published and the solution is hidden until then.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    upload_worksheet(client, course, coordinator_user, now)
    worksheet = Worksheet.objects.get(resource__course=course)
    worksheet.solution_file.delete()

    later = now + timedelta(minutes=1)
    release = now + timedelta(hours=1)
    response = update_worksheet(
        client,
        course,
        coordinator_user,
        worksheet,
        later,
        startTime="null",
        solutionStartTime=release.isoformat(),
        solutionFile=SimpleUploadedFile("solution.pdf", b"New solution"),
    )
    assert response.status_code == 200, response.content
    (hidden,) = visible_worksheets(client, course, viewer, later)
    assert hidden["worksheet_file"]
    assert hidden["solution_file"] is None
    (visible,) = visible_worksheets(client, course, viewer, release)
    assert visible["solution_file"]


@pytest.mark.django_db
def test_solution_is_published_with_worksheet_by_default(setup_worksheets, client):
    """
    Given a scheduled worksheet whose solution has no time of its own,
    When the worksheet is published,
    Then the solution is published with it.
    """
    coordinator_user, viewer, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    upload_worksheet(client, course, coordinator_user, now, release.isoformat())
    assert visible_worksheets(client, course, viewer, now) == []
    (visible,) = visible_worksheets(client, course, viewer, release)
    assert visible["solution_file"]


@pytest.mark.django_db
def test_deleting_solution_file_still_saves_schedule(setup_worksheets, client):
    """
    Given a scheduled worksheet,
    When a coordinator deletes its solution and changes its time in one save,
    Then both changes are saved.
    """
    coordinator_user, _, course = setup_worksheets
    now = timezone.now()
    release = now + timedelta(hours=1)
    upload_worksheet(client, course, coordinator_user, now, release.isoformat())
    worksheet = Worksheet.objects.get(resource__course=course)

    new_release = release + timedelta(hours=1)
    response = update_worksheet(
        client,
        course,
        coordinator_user,
        worksheet,
        now,
        startTime=new_release.isoformat(),
        **{"deleted][0": "solutionFile"},
    )
    assert response.status_code == 200, response.content
    worksheet.refresh_from_db()
    assert not worksheet.solution_file
    assert worksheet.worksheet_file
    assert worksheet.start_time == new_release


@pytest.mark.django_db
def test_times_without_timezone_are_pacific(setup_worksheets, client):
    """
    Given a time from a datetime input, which has no timezone,
    When a worksheet is uploaded,
    Then the time is read as Pacific Time.
    """
    coordinator_user, _, course = setup_worksheets
    response = upload_worksheet(
        client, course, coordinator_user, timezone.now(), "2099-01-15T12:00"
    )
    assert response.status_code == 200, response.content
    worksheet = Worksheet.objects.get(resource__course=course)
    assert worksheet.start_time == parse_datetime("2099-01-15T20:00:00Z")
