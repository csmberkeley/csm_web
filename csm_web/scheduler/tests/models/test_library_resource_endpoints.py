# test names describe the behavior, matching the other test modules
# pylint: disable=missing-function-docstring
import re
from datetime import timedelta

import pytest
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from scheduler.factories import (
    CoordinatorFactory,
    CourseFactory,
    MentorFactory,
    UserFactory,
)
from scheduler.models import LibraryResource, ResourceVersion
from scheduler.views.resource_lib import MAX_UPLOAD_BYTES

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


UPLOADS = "/api/library/uploads/"


@pytest.fixture(name="memory_storage")
def fixture_memory_storage(settings):
    """Swap the library storage for an in-memory one, so tests never touch S3 or disk."""
    settings.STORAGES = {
        **settings.STORAGES,
        "library": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    }


def pdf(name="notes.pdf", size=100, header=b"%PDF-1.4\n"):
    """An upload whose bytes start like a real PDF unless `header` says otherwise."""
    return SimpleUploadedFile(
        name, header + b"x" * (size - len(header)), content_type="application/pdf"
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("memory_storage")
def test_upload_then_create_with_returned_ref(client):
    mentor = MentorFactory.create()
    client.force_login(mentor.user)

    upload = client.post(UPLOADS, {"file": pdf(), "course": mentor.course.pk})
    assert upload.status_code == 201
    file_ref = upload.json()["fileRef"]
    # random name under the course, not the user's filename
    assert re.fullmatch(rf"s3:library/{mentor.course.pk}/[0-9a-f]{{32}}\.pdf", file_ref)
    assert storages["library"].exists(file_ref[len("s3:") :])

    create = post_json(
        client, LIBRARY, new_resource_data(mentor.course, file_ref=file_ref)
    )
    assert create.status_code == 201


@pytest.mark.django_db
@pytest.mark.usefixtures("memory_storage")
def test_listing_gives_a_url_for_uploaded_files(client):
    course = CourseFactory.create()
    resource = publish(course, "uploaded")
    resource.published_version_ref.file_ref = "s3:library/1/" + "a" * 32 + ".pdf"
    resource.published_version_ref.save()
    publish(course, "linked")

    client.force_login(UserFactory.create())
    by_title = {
        r["title"]: r for r in client.get(LIBRARY, {"course": course.pk}).json()
    }

    # the ref stays as stored (for edits); file_url is from the storage
    assert by_title["uploaded"]["fileRef"].startswith("s3:")
    assert by_title["uploaded"]["fileUrl"].endswith("library/1/" + "a" * 32 + ".pdf")
    assert by_title["linked"]["fileUrl"] == "https://example.com"


@pytest.mark.django_db
@pytest.mark.usefixtures("memory_storage")
def test_upload_rejects_students_bad_types_and_big_files(client):
    mentor = MentorFactory.create()

    client.force_login(UserFactory.create())
    assert (
        client.post(UPLOADS, {"file": pdf(), "course": mentor.course.pk}).status_code
        == 403
    )

    client.force_login(mentor.user)
    bad_type = client.post(
        UPLOADS, {"file": pdf("page.html"), "course": mentor.course.pk}
    )
    assert bad_type.status_code == 400
    too_big = client.post(
        UPLOADS,
        {"file": pdf(size=MAX_UPLOAD_BYTES + 1), "course": mentor.course.pk},
    )
    assert too_big.status_code == 400


@pytest.mark.django_db
def test_create_rejects_refs_outside_library_uploads(client):
    mentor = MentorFactory.create()
    client.force_login(mentor.user)

    response = post_json(
        client,
        LIBRARY,
        new_resource_data(mentor.course, file_ref="s3:secrets/keys.txt"),
    )

    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.usefixtures("memory_storage")
def test_upload_checks_contents_not_just_extension(client):
    mentor = MentorFactory.create()
    client.force_login(mentor.user)

    # a web page renamed to .pdf
    renamed = client.post(
        UPLOADS,
        {"file": pdf(header=b"<html><script>"), "course": mentor.course.pk},
    )
    assert renamed.status_code == 400
    # code files have no header to check, so they're shared as links instead
    code = client.post(
        UPLOADS,
        {"file": pdf("hw.py", header=b"print(1)\n"), "course": mentor.course.pk},
    )
    assert code.status_code == 400
    # a real PNG header passes
    png = client.post(
        UPLOADS,
        {
            "file": pdf("diagram.png", header=b"\x89PNG\r\n\x1a\n"),
            "course": mentor.course.pk,
        },
    )
    assert png.status_code == 201


TAGS = "/api/library/tags/"


@pytest.mark.django_db
def test_only_coordinators_add_and_delete_tags(client):
    coordinator = CoordinatorFactory.create()
    course = coordinator.course
    mentor = MentorFactory.create(course=course)

    client.force_login(mentor.user)
    assert (
        post_json(client, TAGS, {"course": course.pk, "name": "trees"}).status_code
        == 403
    )

    client.force_login(coordinator.user)
    created = post_json(client, TAGS, {"course": course.pk, "name": "  Trees "})
    assert created.status_code == 201
    assert created.json()["name"] == "trees"  # cleaned like resource tags

    # anyone can read the list, for filtering
    client.force_login(mentor.user)
    assert [t["name"] for t in client.get(TAGS, {"course": course.pk}).json()] == [
        "trees"
    ]
    assert client.delete(f"{TAGS}{created.json()['id']}/").status_code == 403


@pytest.mark.django_db
def test_tag_names_must_be_new_short_and_not_weeks(client):
    coordinator = CoordinatorFactory.create()
    course = coordinator.course
    client.force_login(coordinator.user)
    post_json(client, TAGS, {"course": course.pk, "name": "trees"})

    for name in ("trees", "week 3", "", "x" * 21):
        response = post_json(client, TAGS, {"course": course.pk, "name": name})
        assert response.status_code == 400, name


@pytest.mark.django_db
def test_resources_only_take_the_courses_tags(client):
    coordinator = CoordinatorFactory.create()
    course = coordinator.course
    mentor = MentorFactory.create(course=course)
    client.force_login(coordinator.user)
    post_json(client, TAGS, {"course": course.pk, "name": "trees"})

    client.force_login(mentor.user)
    unknown = post_json(
        client, LIBRARY, new_resource_data(course, tags=["trees", "made up"])
    )
    assert unknown.status_code == 400
    assert "made up" in str(unknown.json())

    known = post_json(
        client, LIBRARY, new_resource_data(course, tags=["trees", "week 4"])
    )
    assert known.status_code == 201
    assert LibraryResource.objects.get().tags == ["trees", "week 4"]


@pytest.mark.django_db
def test_deleting_a_tag_removes_it_from_resources(client):
    coordinator = CoordinatorFactory.create()
    course = coordinator.course
    client.force_login(coordinator.user)
    tag = post_json(client, TAGS, {"course": course.pk, "name": "trees"}).json()
    resource = publish(course, "Tree practice")
    resource.tags = ["trees", "week 4"]
    resource.save()

    assert client.delete(f"{TAGS}{tag['id']}/").status_code == 204

    resource.refresh_from_db()
    assert resource.tags == ["week 4"]
    assert client.get(TAGS, {"course": course.pk}).json() == []


def pending_edit(resource, version_number, title="edit"):
    return ResourceVersion.objects.create(
        resource=resource,
        version_number=version_number,
        title=title,
        file_ref=f"https://example.com/v{version_number}",
        resource_type="pdf",
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "first, second", [("approved", "rejected"), ("rejected", "approved")]
)
def test_second_coordinator_cannot_overturn_a_review(client, first, second):
    """Two coordinators on the same submission: the second review is refused, not applied."""
    coordinator = CoordinatorFactory.create()
    other = CoordinatorFactory.create(course=coordinator.course)
    resource = publish(coordinator.course, "v1")
    edit = pending_edit(resource, 2)
    review = f"/api/library/versions/{edit.pk}/review/"

    client.force_login(coordinator.user)
    assert post_json(client, review, {"status": first}).status_code == 200
    client.force_login(other.user)
    response = post_json(client, review, {"status": second})

    assert response.status_code == 400
    edit.refresh_from_db()
    resource.refresh_from_db()
    assert edit.status == first
    # published only if the first review approved it
    assert (resource.published_version_ref == edit) == (first == "approved")


@pytest.mark.django_db
@pytest.mark.parametrize("endpoint", ["review/", "approve/"])
def test_approving_an_older_version_over_a_newer_one_is_refused(client, endpoint):
    """Both review APIs: approving v2 after v3 is live would roll the resource back."""
    coordinator = CoordinatorFactory.create()
    resource = publish(coordinator.course, "v1")
    older = pending_edit(resource, 2)
    newer = pending_edit(resource, 3)
    client.force_login(coordinator.user)
    post_json(
        client, f"/api/library/versions/{newer.pk}/review/", {"status": "approved"}
    )

    response = post_json(
        client, f"/api/library/versions/{older.pk}/{endpoint}", {"status": "approved"}
    )

    assert response.status_code == 400
    resource.refresh_from_db()
    assert resource.published_version_ref == newer
    # the stale version can still be cleared out of the queue
    assert (
        post_json(
            client, f"/api/library/versions/{older.pk}/review/", {"status": "rejected"}
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_only_one_pending_edit_at_a_time(client):
    mentor = MentorFactory.create()
    resource = publish(mentor.course, "v1", uploader=mentor.user)
    client.force_login(mentor.user)
    edit = {"title": "v2", "resource_type": "pdf", "file_ref": "https://example.com/v2"}

    assert (
        post_json(client, f"{LIBRARY}{resource.pk}/versions/", edit).status_code == 201
    )
    response = post_json(client, f"{LIBRARY}{resource.pk}/versions/", edit)

    assert response.status_code == 400
    assert "waiting for review" in response.json()["error"]
    assert resource.resourceversion_set.filter(status="pending").count() == 1
