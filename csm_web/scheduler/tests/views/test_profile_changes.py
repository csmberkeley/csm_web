"""Tests for approving and rejecting changes to mentors' profiles."""

from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient
from scheduler.admin import highlight_changes
from scheduler.factories import (
    CoordinatorFactory,
    CourseFactory,
    MentorFactory,
    UserFactory,
)
from scheduler.models import ProfileChange, User
from scheduler.utils.profile_changes import change_version


@pytest.fixture(autouse=True)
def fixture_media(settings, tmp_path):
    """Store photos in a temporary folder."""
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture(name="course")
def fixture_course():
    """A course that anyone can join."""
    return CourseFactory.create(is_restricted=False)


@pytest.fixture(name="mentor")
def fixture_mentor(course):
    """The user of a mentor with an approved profile."""
    user = UserFactory.create(first_name="Ada", last_name="Lovelace")
    MentorFactory.create(user=user, course=course)
    User.objects.filter(pk=user.pk).update(pronouns="She/her", bio="Old bio")
    user.refresh_from_db()
    return user


@pytest.fixture(name="coordinator")
def fixture_coordinator(course):
    """The user of a coordinator of the mentor's course."""
    return CoordinatorFactory.create(user=UserFactory.create(), course=course).user


def login(user):
    """Get a client that is logged in as the user."""
    client = APIClient()
    client.force_login(user)
    return client


def edit(user, **fields):
    """Edit a user's own profile, returning what the profile page gets back."""
    response = login(user).patch(reverse("userinfo"), fields, format="json")
    assert response.status_code == 200
    return response.json()


def upload_photo(user, color="red"):
    """Upload a profile photo for the user."""
    file = BytesIO()
    Image.new("RGB", (50, 50), color).save(file, "PNG")
    photo = SimpleUploadedFile("photo.png", file.getvalue(), content_type="image/png")
    response = login(user).post(
        reverse("userinfo_photo"), {"photo": photo}, format="multipart"
    )
    assert response.status_code == 200
    return response.json()


def review(reviewer, change, decision, version=None, reason=""):
    """Approve or reject a change through the admin page."""
    return login(reviewer).post(
        reverse("admin:scheduler_profilechange_review", args=(change.pk,)),
        {
            "decision": decision,
            "version": version or change_version(change),
            "reason": reason,
        },
    )


def stored_photos(tmp_path):
    """List the photo files that exist."""
    return list(tmp_path.glob("profile_photos/*"))


@pytest.mark.django_db
def test_mentor_changes_wait_for_approval(mentor, coordinator):
    """A mentor's edits only reach their profile once approved."""
    info = edit(mentor, firstName="Grace", lastName="Hopper", bio="New bio")
    assert (info["firstName"], info["bio"]) == ("Ada", "Old bio")
    assert info["requiresReview"] is True
    assert info["latestChange"]["status"] == "pending"
    assert info["latestChange"]["bio"] == "New bio"
    assert info["latestChange"]["pronouns"] is None

    change = ProfileChange.objects.get()
    review(coordinator, change, "approve")

    mentor.refresh_from_db()
    change.refresh_from_db()
    assert mentor.get_full_name() == "Grace Hopper"
    assert (mentor.bio, mentor.pronouns) == ("New bio", "She/her")
    assert change.status == ProfileChange.Status.APPROVED
    assert change.reviewed_by == coordinator


@pytest.mark.django_db
def test_rejected_changes_are_not_used(mentor, coordinator):
    """Rejecting keeps the profile as it is, and tells the mentor why."""
    edit(mentor, bio="Rude bio")
    review(coordinator, ProfileChange.objects.get(), "reject", reason="Be nice")

    info = login(mentor).get(reverse("userinfo")).json()
    assert info["bio"] == "Old bio"
    assert info["latestChange"]["status"] == "rejected"
    assert info["latestChange"]["rejectionReason"] == "Be nice"


@pytest.mark.django_db
def test_edits_update_the_same_pending_change(mentor):
    """Editing again replaces what's pending, and undoing the edits withdraws it."""
    edit(mentor, bio="First")
    edit(mentor, pronouns="They/them")
    change = ProfileChange.objects.get()
    assert (change.bio, change.pronouns) == ("First", "They/them")

    edit(mentor, bio="Old bio", pronouns="She/her")
    assert not ProfileChange.objects.exists()


@pytest.mark.django_db
def test_removing_text_waits_for_approval(mentor, coordinator):
    """Clearing the pronouns or bio is reviewed like any other change."""
    info = edit(mentor, bio="", pronouns="")
    assert (info["bio"], info["pronouns"]) == ("Old bio", "She/her")
    assert (info["latestChange"]["bio"], info["latestChange"]["pronouns"]) == ("", "")

    change = ProfileChange.objects.get()
    url = reverse("admin:scheduler_profilechange_change", args=(change.pk,))
    assert b"(removed)" in login(coordinator).get(url).content
    review(coordinator, change, "approve")
    mentor.refresh_from_db()
    assert (mentor.bio, mentor.pronouns) == ("", "")


@pytest.mark.django_db
def test_others_save_without_approval():
    """People who aren't mentors aren't shown publicly, so they don't need approval."""
    info = edit(UserFactory.create(), bio="Student bio")
    assert info["bio"] == "Student bio"
    assert info["requiresReview"] is False
    assert info["latestChange"] is None


@pytest.mark.django_db
def test_new_mentors_profile_is_reviewed(course):
    """What someone wrote before becoming a mentor isn't made public without approval."""
    user = UserFactory.create(bio="Unreviewed", profile_photo="profile_photos/a.png")
    MentorFactory.create(user=user, course=course)

    user.refresh_from_db()
    change = ProfileChange.objects.get(user=user)
    assert (user.bio, user.profile_photo.name) == ("", "")
    assert (change.bio, change.profile_photo.name) == (
        "Unreviewed",
        "profile_photos/a.png",
    )

    # mentoring another section doesn't send an approved profile back
    User.objects.filter(pk=user.pk).update(bio="Approved")
    MentorFactory.create(user=user, course=course)
    user.refresh_from_db()
    assert user.bio == "Approved"


@pytest.mark.django_db(transaction=True)
def test_photos(mentor, coordinator, tmp_path):
    """Photos wait for approval too, and files that are no longer used are deleted."""
    info = upload_photo(mentor)
    assert info["profilePhoto"] is None
    assert info["latestChange"]["profilePhoto"]
    upload_photo(mentor, "green")
    assert len(stored_photos(tmp_path)) == 1

    review(coordinator, ProfileChange.objects.get(), "approve")
    mentor.refresh_from_db()
    approved = mentor.profile_photo.name
    assert approved and mentor.profile_photo.storage.exists(approved)

    upload_photo(mentor, "blue")
    assert len(stored_photos(tmp_path)) == 2
    pending = ProfileChange.objects.get(status=ProfileChange.Status.PENDING)
    review(coordinator, pending, "reject")
    mentor.refresh_from_db()
    assert mentor.profile_photo.name == approved
    assert len(stored_photos(tmp_path)) == 1


@pytest.mark.django_db(transaction=True)
def test_removing_a_photo(mentor, coordinator, tmp_path):
    """Removing an approved photo is reviewed; a photo that's only pending is withdrawn."""

    def remove():
        return login(mentor).delete(reverse("userinfo_photo")).json()

    upload_photo(mentor)
    assert remove()["latestChange"] is None
    assert not stored_photos(tmp_path)

    upload_photo(mentor)
    review(coordinator, ProfileChange.objects.get(), "approve")
    upload_photo(mentor, "green")
    info = remove()
    assert info["profilePhoto"]
    assert info["latestChange"]["photoRemoved"] is True
    # the pending photo is gone, but the approved one stays until the removal is approved
    assert len(stored_photos(tmp_path)) == 1

    # choosing a new photo instead replaces the removal
    assert upload_photo(mentor, "blue")["latestChange"]["photoRemoved"] is False
    remove()
    pending = ProfileChange.objects.get(status=ProfileChange.Status.PENDING)
    url = reverse("admin:scheduler_profilechange_change", args=(pending.pk,))
    assert b"(removed)" in login(coordinator).get(url).content
    review(coordinator, pending, "approve")
    mentor.refresh_from_db()
    assert not mentor.profile_photo
    assert not stored_photos(tmp_path)


@pytest.mark.django_db
def test_cannot_approve_unseen_changes(mentor, coordinator):
    """A change edited after the reviewer opened it isn't approved."""
    edit(mentor, bio="Nice bio")
    seen = change_version(ProfileChange.objects.get())
    edit(mentor, bio="Rude bio")

    review(coordinator, ProfileChange.objects.get(), "approve", version=seen)

    mentor.refresh_from_db()
    assert mentor.bio == "Old bio"
    assert ProfileChange.objects.get().status == ProfileChange.Status.PENDING


@pytest.mark.django_db
def test_who_can_review(mentor, course):
    """Coordinators review their own courses' mentors, but not themselves; superusers anyone."""
    edit(mentor, bio="New bio")
    change = ProfileChange.objects.get()
    other_coordinator = CoordinatorFactory.create(
        user=UserFactory.create(), course=CourseFactory.create(is_restricted=False)
    ).user
    CoordinatorFactory.create(user=mentor, course=course)
    mentor.refresh_from_db()

    for user in (UserFactory.create(), other_coordinator, mentor):
        page = login(user).get(
            reverse("admin:scheduler_profilechange_change", args=(change.pk,))
        )
        assert b"New bio" not in page.content
        review(user, change, "approve")
        change.refresh_from_db()
        assert change.status == ProfileChange.Status.PENDING

    superuser = UserFactory.create(is_staff=True, is_superuser=True)
    review(superuser, change, "approve")
    change.refresh_from_db()
    assert change.status == ProfileChange.Status.APPROVED


@pytest.mark.django_db
def test_admin_pages(mentor, coordinator):
    """The review page shows both versions, and escapes what the mentor wrote."""
    edit(mentor, bio="<script>alert(1)</script>")
    upload_photo(mentor)
    client = login(coordinator)
    change = ProfileChange.objects.get()
    url = reverse("admin:scheduler_profilechange_change", args=(change.pk,))

    page = client.get(url).content.decode()
    assert "Old bio" in page and "&lt;script&gt;alert(1)" in page
    assert "<script>alert(1)" not in page
    assert 'value="approve"' in page

    listing = client.get(reverse("admin:scheduler_profilechange_changelist"))
    assert b"Ada Lovelace" in listing.content

    review(coordinator, change, "approve")
    page = client.get(url).content.decode()
    assert 'value="approve"' not in page


@pytest.mark.parametrize(
    "now, new, expected",
    [
        (
            "I like <b>cats</b> and tea",
            "I like <b>dogs</b> and tea",
            (
                "I like <del>&lt;b&gt;cats&lt;/b&gt;</del> and tea",
                "I like <ins>&lt;b&gt;dogs&lt;/b&gt;</ins> and tea",
            ),
        ),
        # marking everything wouldn't help
        ("Something else", "A new bio", ("Something else", "A new bio")),
        ("", "A new bio", ("", "A new bio")),
    ],
)
def test_highlight_changes(now, new, expected):
    """Changed words are marked, and what the mentor wrote is still escaped."""
    assert highlight_changes(now, new) == expected
