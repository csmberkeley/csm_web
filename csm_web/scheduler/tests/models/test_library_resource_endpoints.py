# test names describe the behavior, matching the other test modules
# pylint: disable=missing-function-docstring
from datetime import timedelta

import pytest
from django.utils import timezone
from scheduler.factories import (
    CoordinatorFactory,
    CourseFactory,
    MentorFactory,
    UserFactory,
)
from scheduler.models import LibraryResource, ResourceVersion

LIBRARY = "/api/library/resources/"


def post_json(client, url, data):
    return client.post(url, data, content_type="application/json")


def publish(course, title, uploader=None):
    resource = LibraryResource.objects.create(course=course, uploader=uploader)
    version = ResourceVersion.objects.create(
        resource=resource,
        title=title,
        file_ref="https://example.com",
        resource_type=ResourceVersion.ResourceType.PDF,
        status=ResourceVersion.Status.APPROVED,
    )
    resource.published_version_ref = version
    resource.save()
    return resource


def new_resource_data(course, **overrides):
    return {
        "course": course.pk,
        "title": "Python Tutor",
        "resource_type": "file",
        "file_ref": "https://pythontutor.com",
        **overrides,
    }


@pytest.mark.django_db
def test_get_lists_newest_first(client):
    course = CourseFactory.create()
    publish(course, "older")
    publish(course, "newer")

    client.force_login(UserFactory.create())
    response = client.get(LIBRARY, {"course": course.pk})

    assert response.status_code == 200
    assert [r["title"] for r in response.json()] == ["newer", "older"]
    assert "createdAt" in response.json()[0]


@pytest.mark.django_db
def test_create_without_category_or_description(client):
    """Both are optional; omitting them used to be a 500."""
    mentor = MentorFactory.create()
    client.force_login(mentor.user)

    response = post_json(client, LIBRARY, new_resource_data(mentor.course))

    assert response.status_code == 201
    assert ResourceVersion.objects.get().status == ResourceVersion.Status.PENDING


@pytest.mark.django_db
def test_create_rejects_non_http_link(client):
    mentor = MentorFactory.create()
    client.force_login(mentor.user)

    response = post_json(
        client,
        LIBRARY,
        new_resource_data(mentor.course, file_ref="javascript:alert(1)"),
    )

    assert response.status_code == 400
    assert not LibraryResource.objects.exists()


@pytest.mark.django_db
def test_edit_creates_pending_version_and_keeps_published(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "old title", uploader=mentor.user)
    client.force_login(mentor.user)

    response = post_json(
        client,
        f"{LIBRARY}{resource.pk}/versions/",
        {
            "title": "new title",
            "resource_type": "pdf",
            "file_ref": "https://example.com/v2",
        },
    )

    assert response.status_code == 201
    assert response.json()["versionNumber"] == 2
    resource.refresh_from_db()
    # still the old version until a coordinator approves the edit
    assert resource.published_version_ref.title == "old title"


@pytest.mark.django_db
def test_only_uploader_or_coordinator_can_edit(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "t", uploader=UserFactory.create())
    client.force_login(mentor.user)

    response = post_json(
        client,
        f"{LIBRARY}{resource.pk}/versions/",
        {"title": "x", "resource_type": "pdf", "file_ref": "https://example.com"},
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_coordinator_approves_edit_and_it_publishes(client):
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "old title")
    pending = ResourceVersion.objects.create(
        resource=resource,
        version_number=2,
        title="new title",
        file_ref="https://example.com/v2",
        resource_type="pdf",
    )
    client.force_login(coordinator.user)

    listed = client.get(
        "/api/library/pending/", {"course": coordinator.course.pk}
    ).json()
    assert [v["id"] for v in listed] == [pending.pk]

    response = post_json(
        client, f"/api/library/versions/{pending.pk}/review/", {"status": "approved"}
    )

    assert response.status_code == 200
    resource.refresh_from_db()
    assert resource.published_version_ref == pending
    assert client.get(LIBRARY).json()[0]["title"] == "new title"
    assert (
        client.get("/api/library/pending/", {"course": coordinator.course.pk}).json()
        == []
    )


@pytest.mark.django_db
def test_reject_leaves_published_version(client):
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "old title")
    pending = ResourceVersion.objects.create(
        resource=resource,
        version_number=2,
        title="x",
        file_ref="https://e.com",
        resource_type="pdf",
    )
    client.force_login(coordinator.user)

    response = post_json(
        client, f"/api/library/versions/{pending.pk}/review/", {"status": "rejected"}
    )

    assert response.status_code == 200
    resource.refresh_from_db()
    assert resource.published_version_ref.title == "old title"


@pytest.mark.django_db
def test_mentor_cannot_review_or_see_pending(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "t")
    pending = ResourceVersion.objects.create(
        resource=resource,
        version_number=2,
        title="x",
        file_ref="https://e.com",
        resource_type="pdf",
    )
    client.force_login(mentor.user)

    assert (
        client.get("/api/library/pending/", {"course": mentor.course.pk}).status_code
        == 403
    )
    response = post_json(
        client, f"/api/library/versions/{pending.pk}/review/", {"status": "approved"}
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_review_rejects_overlong_feedback(client):
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "t")
    pending = ResourceVersion.objects.create(
        resource=resource,
        version_number=2,
        title="x",
        file_ref="https://e.com",
        resource_type="pdf",
    )
    client.force_login(coordinator.user)

    response = post_json(
        client,
        f"/api/library/versions/{pending.pk}/review/",
        {"status": "rejected", "feedback": "x" * 201},
    )

    assert response.status_code == 400
    pending.refresh_from_db()
    assert pending.status == ResourceVersion.Status.PENDING


@pytest.mark.django_db
def test_coordinator_archives_and_restores(client):
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "t")
    client.force_login(coordinator.user)
    url = f"{LIBRARY}{resource.pk}/archive/"

    assert post_json(client, url, {}).status_code == 200  # archived defaults to true
    assert client.get(LIBRARY).json() == []

    assert post_json(client, url, {"archived": False}).status_code == 200
    assert [r["title"] for r in client.get(LIBRARY).json()] == ["t"]


@pytest.mark.django_db
def test_mentor_cannot_archive(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "t", uploader=mentor.user)
    client.force_login(mentor.user)

    response = post_json(client, f"{LIBRARY}{resource.pk}/archive/", {})

    assert response.status_code == 403
    resource.refresh_from_db()
    assert resource.archived_status is False


@pytest.mark.django_db
def test_archive_rejects_non_boolean(client):
    """'false' as a string would otherwise be truthy and archive the resource."""
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "t")
    client.force_login(coordinator.user)

    response = post_json(
        client, f"{LIBRARY}{resource.pk}/archive/", {"archived": "false"}
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_my_submissions_shows_pending_and_rejected_with_feedback(client):
    mentor = MentorFactory.create()
    live = publish(mentor.course, "live", uploader=mentor.user)
    pending = ResourceVersion.objects.create(
        resource=live,
        version_number=2,
        title="pending edit",
        file_ref="https://e.com",
        resource_type="pdf",
    )
    rejected = ResourceVersion.objects.create(
        resource=live,
        version_number=3,
        title="rejected edit",
        file_ref="https://e.com",
        resource_type="pdf",
        status=ResourceVersion.Status.REJECTED,
        feedback="Link is broken",
    )
    # someone else's pending submission must not leak into this list
    other = LibraryResource.objects.create(
        course=mentor.course, uploader=UserFactory.create()
    )
    ResourceVersion.objects.create(
        resource=other, title="not mine", file_ref="https://e.com", resource_type="pdf"
    )
    client.force_login(mentor.user)

    mine = client.get("/api/library/mine/", {"course": mentor.course.pk}).json()

    # newest first; the approved, live version is left out
    assert [v["id"] for v in mine] == [rejected.pk, pending.pk]
    assert mine[0]["feedback"] == "Link is broken"


@pytest.mark.django_db
def test_my_submissions_drops_old_rejections(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "live", uploader=mentor.user)
    old = ResourceVersion.objects.create(
        resource=resource,
        version_number=2,
        title="old",
        file_ref="https://e.com",
        resource_type="pdf",
        status=ResourceVersion.Status.REJECTED,
    )
    # timestamp is auto_now_add, so backdate it with update()
    ResourceVersion.objects.filter(pk=old.pk).update(
        timestamp=timezone.now() - timedelta(days=31)
    )
    client.force_login(mentor.user)

    assert client.get("/api/library/mine/", {"course": mentor.course.pk}).json() == []
