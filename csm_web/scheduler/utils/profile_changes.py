"""
Saving and reviewing profiles. Mentors' profiles are public, so their changes have to be approved.

Everything here locks the user's row first, so that changes and reviews happen one at a time.
"""

from django.db import transaction
from django.utils import timezone

from ..models import ProfileChange, User, delete_stored_photo

NAME_FIELDS = ("first_name", "last_name")


class OutdatedReviewError(Exception):
    """The change was edited or reviewed since the reviewer opened it."""


def requires_review(user):
    """Whether changes to the user's profile have to be approved."""
    return user.mentor_set.exists()


def _lock(user_id):
    """Lock a user, returning the latest version of them and their pending change, if any."""
    user = User.objects.select_for_update().get(pk=user_id)
    change = user.profilechange_set.filter(status=ProfileChange.Status.PENDING).first()
    return user, change


def save_profile_text(user, fields):
    """
    Save the given names, pronouns and bio, or submit them for approval for a mentor.

    Returns the updated user.
    """
    with transaction.atomic():
        user, change = _lock(user.pk)
        change = change or ProfileChange(user=user)
        review = requires_review(user)
        before = {field: getattr(change, field) for field in change.TEXT_FIELDS}
        live = {}

        # the two names are one change, so they're always approved together
        if any(field in fields for field in NAME_FIELDS):
            current = user if change.first_name is None else change
            names = {
                field: fields.get(field, getattr(current, field))
                for field in NAME_FIELDS
            }
            unchanged = all(names[field] == getattr(user, field) for field in names)
            for field, value in names.items():
                setattr(change, field, value if review and not unchanged else None)
            if not review:
                live.update(names)

        for field in ("pronouns", "bio"):
            if field not in fields:
                continue
            value = fields[field]
            waits = review and value != getattr(user, field)
            setattr(change, field, value if waits else None)
            if not waits:
                live[field] = value

        if live:
            for field, value in live.items():
                setattr(user, field, value)
            user.save(update_fields=list(live))
        if before != {field: getattr(change, field) for field in change.TEXT_FIELDS}:
            _save_or_discard(change)
    return user


def save_profile_photo(user, content, extension):
    """Save a new photo, or submit it for approval for a mentor, returning the updated user."""
    # upload before locking, so the lock isn't held across the storage call
    upload = ProfileChange(user=user)
    upload.profile_photo.save(f"photo.{extension}", content, save=False)
    name = upload.profile_photo.name
    try:
        with transaction.atomic():
            user, change = _lock(user.pk)
            replaced = []
            if requires_review(user):
                change = change or ProfileChange(user=user)
                replaced.append(change.profile_photo.name)
                change.profile_photo = name
                change.photo_removed = False
                change.save()
            else:
                replaced.append(user.profile_photo.name)
                user.profile_photo = name
                user.save(update_fields=["profile_photo"])
                if change and change.profile_photo:
                    replaced.append(change.profile_photo.name)
                    change.profile_photo = ""
                    _save_or_discard(change)
    except Exception:
        # nothing references the new upload, so it would otherwise stay in the public bucket
        delete_stored_photo(upload, name)
        raise
    _delete_photos(user, replaced)
    return user


def remove_profile_photo(user):
    """
    Remove the user's photo, or submit its removal for approval for a mentor.

    A new photo that is still waiting for approval is withdrawn. Returns the updated user.
    """
    with transaction.atomic():
        user, change = _lock(user.pk)
        change = change or ProfileChange(user=user)
        removed = [change.profile_photo.name]
        change.profile_photo = ""
        change.photo_removed = requires_review(user) and bool(user.profile_photo)
        if not change.photo_removed:
            removed.append(user.profile_photo.name)
            user.profile_photo = ""
            user.save(update_fields=["profile_photo"])
        _save_or_discard(change)
    _delete_photos(user, removed)
    return user


def approve_change(change, version, reviewer):
    """Put a pending change on the user's profile."""
    with transaction.atomic():
        user, change = _lock_for_review(change, version)
        fields = [
            field for field in change.TEXT_FIELDS if getattr(change, field) is not None
        ]
        for field in fields:
            setattr(user, field, getattr(change, field))
        replaced = []
        if change.profile_photo or change.photo_removed:
            replaced.append(user.profile_photo.name)
            user.profile_photo = change.profile_photo.name
            fields.append("profile_photo")
        user.save(update_fields=fields)
        _finish_review(change, ProfileChange.Status.APPROVED, reviewer)
    _delete_photos(user, replaced)


def reject_change(change, version, reviewer, reason=""):
    """Turn down a pending change, leaving the user's profile as it is."""
    with transaction.atomic():
        user, change = _lock_for_review(change, version)
        rejected_photo = change.profile_photo.name
        change.rejection_reason = reason
        _finish_review(change, ProfileChange.Status.REJECTED, reviewer)
    _delete_photos(user, [rejected_photo])


def change_version(change):
    """Identifies what a reviewer saw, so that they can't approve something newer unseen."""
    return change.updated_at.isoformat()


def _lock_for_review(change, version):
    """Lock a pending change, checking that it's still what the reviewer saw."""
    user, latest = _lock(change.user_id)
    if not latest or latest.pk != change.pk or change_version(latest) != version:
        raise OutdatedReviewError
    return user, latest


def _finish_review(change, status, reviewer):
    """Record the outcome of a review."""
    change.status = status
    change.reviewed_by = reviewer
    change.reviewed_at = timezone.now()
    change.profile_photo = ""
    change.save()


def _save_or_discard(change):
    """Save a pending change, or delete it if nothing is left to review."""
    if not change.changes_nothing():
        change.save()
    elif change.pk:
        change.delete()


def _delete_photos(owner, names):
    """Delete photo files that are no longer used."""
    for name in names:
        if name:
            delete_stored_photo(owner, name)
