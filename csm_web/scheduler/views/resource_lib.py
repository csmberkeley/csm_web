import os
import re
import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError as ModelValidationError
from django.core.files.storage import storages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import (
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ..models import Coordinator, LibraryResource, LibraryTag, Mentor, ResourceVersion
from ..serializers import LibraryResourceSerializer, ResourceVersionSerializer
from .utils import logger

# the week picker's tags; reserved, so coordinators can't make a topic tag that looks like one
WEEK_TAG = re.compile(r"week \d+")

# file_refs for uploaded files are "s3:<storage name>" rather than a url, because the
# bucket is private: a stored url would either be public or expire. A fresh signed
# link is made each time the resource is listed (see file_url).
UPLOAD_REF_PREFIX = "s3:"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# Uploadable types (the form's PDF and image types) and the bytes each file must start
# with. The extension alone is just a name the uploader chose, so a renamed .exe or
# .html would pass; checking the header means a ".pdf" really is a PDF. Code and other
# text files aren't uploadable since they have no header to check (link them instead),
# and html/svg are left out because a browser would run scripts in them.
UPLOAD_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "gif": (b"GIF87a", b"GIF89a"),
}


def file_url(file_ref):
    """A link the browser can open: a signed, expiring url for uploads, else the link itself."""
    if file_ref.startswith(UPLOAD_REF_PREFIX):
        return storages["library"].url(file_ref[len(UPLOAD_REF_PREFIX) :])
    return file_ref


def serialize_library_resource(resource):
    """
    Serialize a library resource with the metadata needed for frontend resource cards.
    Assumes the resource has an approved published version.
    """
    version = resource.published_version_ref
    uploader = resource.uploader
    category = resource.category
    return {
        "id": resource.id,
        "title": version.title,
        "description": version.description,
        "resource_type": version.resource_type,
        "file_ref": version.file_ref,
        # file_ref is kept for edits; file_url is what the Open button uses
        "file_url": file_url(version.file_ref),
        "version_number": version.version_number,
        "tags": resource.tags,
        # the library UI sorts by and displays the upload date
        "created_at": resource.created_at,
        "course": {
            "id": resource.course.id,
            "name": resource.course.name,
            "title": resource.course.title,
        },
        "category": (
            {"id": category.id, "name": category.name} if category is not None else None
        ),
        "uploader": (
            {
                "id": uploader.id,
                "first_name": uploader.first_name,
                "last_name": uploader.last_name,
            }
            if uploader is not None
            else None
        ),
    }


def create_library_resource(request):
    """Create a pending library resource submission"""
    if not request.user.is_authenticated:
        raise NotAuthenticated("You must be logged in to submit a resource")

    required_fields = (
        "course",
        "resource_type",
    )

    missing_fields = [field for field in required_fields if field not in request.data]
    if missing_fields:
        raise ValidationError(
            {field: ["This field is required."] for field in missing_fields}
        )

    resource_data = {
        "course": request.data["course"],
        # category is optional on the model; indexing crashed with a 500 when it was omitted
        "category": request.data.get("category"),
        "tags": request.data.get("tags", []),
    }

    resource_serializer = LibraryResourceSerializer(
        data=resource_data,
        context={"request": request},
    )

    resource_serializer.is_valid(raise_exception=True)

    course = resource_serializer.validated_data["course"]
    category = resource_serializer.validated_data.get("category")
    if category is not None and category.course_id != course.id:
        raise ValidationError(
            {"category": ["The category must belong to the selected course."]}
        )
    is_mentor = Mentor.objects.filter(
        user=request.user,
        course=course,
    ).exists()

    is_coordinator = Coordinator.objects.filter(
        user=request.user,
        course=course,
    ).exists()

    if not (is_mentor or is_coordinator):
        raise PermissionDenied("You must be a mentor or coordinator for this course.")

    # topic tags come from the course's coordinator-managed list (see library_tags);
    # "week N" is always allowed since the form's week picker sends it
    allowed = set(
        LibraryTag.objects.filter(course=course).values_list("name", flat=True)
    )
    unknown = [
        tag
        for tag in resource_serializer.validated_data.get("tags", [])
        if tag not in allowed and not WEEK_TAG.fullmatch(tag)
    ]
    if unknown:
        raise ValidationError(
            {"tags": [f"Not a tag for this course: {', '.join(unknown)}."]}
        )

    version_data = {
        # .get so a missing field becomes a 400 from the serializer instead of a KeyError 500
        "title": request.data.get("title", ""),
        "description": request.data.get("description", ""),
        "file_ref": request.data.get("file_ref", ""),
        "resource_type": request.data["resource_type"],
    }

    with transaction.atomic():
        resource = resource_serializer.save(
            uploader=request.user,
            archived_status=False,
        )
        version_data["resource"] = resource.pk
        version_serializer = ResourceVersionSerializer(data=version_data)
        version_serializer.is_valid(raise_exception=True)
        version = version_serializer.save(
            version_number=1,
            status=ResourceVersion.Status.PENDING,
            reviewer=None,
        )
    resource_output = LibraryResourceSerializer(
        resource,
        context={"request": request},
    ).data

    version_output = ResourceVersionSerializer(
        version,
        context={"request": request},
    ).data

    response_data = {
        "resource": resource_output,
        "version": version_output,
    }
    return Response(
        response_data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "POST"])
def library_resources(request):
    """
    Endpoint: /api/library/resources/
    Returns all approved, published, non-archived library resources.

    query params (optional):
    course - course id to filter by
    category - resource category id to filter by
    type - resource type to filter by (e.g. "pdf", "file")
    search - case-insensitive substring match on the resource title
    """
    if request.method == "POST":
        return create_library_resource(request)

    resources = (
        LibraryResource.objects.filter(
            archived_status=False,
            published_version_ref__isnull=False,
            published_version_ref__status=ResourceVersion.Status.APPROVED,
            course__is_restricted=False,
        )
        .select_related("published_version_ref", "course", "category", "uploader")
        .order_by(
            # the model's default ordering is oldest-first; the library lists newest first
            "-created_at"
        )
    )

    course_id = request.query_params.get("course")
    category_id = request.query_params.get("category")
    resource_type = request.query_params.get("type")
    search = request.query_params.get("search")

    for name, value in (("course", course_id), ("category", category_id)):
        if value is not None and not value.isdigit():
            return Response(
                {"error": f"'{name}' must be an integer id"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    if (
        resource_type is not None
        and resource_type not in ResourceVersion.ResourceType.values
    ):
        return Response(
            {"error": f"'type' must be one of {ResourceVersion.ResourceType.values}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if course_id is not None:
        resources = resources.filter(course_id=course_id)
    if category_id is not None:
        resources = resources.filter(category_id=category_id)
    if resource_type is not None:
        resources = resources.filter(published_version_ref__resource_type=resource_type)
    if search:
        resources = resources.filter(
            published_version_ref__title__icontains=search.strip()
        )

    return Response([serialize_library_resource(resource) for resource in resources])


def is_course_coordinator(user, course):
    """Whether the user coordinates the course (the edit, archive and review permission)."""
    return Coordinator.objects.filter(user=user, course=course).exists()


@api_view(["POST"])
def library_resource_versions(request, pk):
    """
    Endpoint: /api/library/resources/<pk>/versions/
    Propose an edit to a resource. Edits go through review like new resources, so this
    creates the next pending version; the published one stays live until it is approved.
    Only the original uploader or a course coordinator may edit.

    request data: title, description, file_ref, resource_type
    """
    resource = get_object_or_404(LibraryResource, pk=pk, archived_status=False)
    if not (
        resource.uploader == request.user
        or is_course_coordinator(request.user, resource.course)
    ):
        raise PermissionDenied(
            "Only the uploader or a coordinator can edit this resource."
        )

    version_serializer = ResourceVersionSerializer(
        data={
            "resource": resource.pk,
            "title": request.data.get("title", ""),
            "description": request.data.get("description", ""),
            "file_ref": request.data.get("file_ref", ""),
            "resource_type": request.data.get("resource_type", ""),
        }
    )
    # version_number is read-only, so DRF's (resource, version_number) uniqueness check only
    # sees the model default of 1 and always fails for an edit. The number is assigned under
    # the row lock below instead, and the DB constraint still backs it.
    version_serializer.validators = []
    version_serializer.is_valid(raise_exception=True)

    with transaction.atomic():
        # lock the resource so two simultaneous edits can't both pick the same version number
        LibraryResource.objects.select_for_update().get(pk=resource.pk)
        # one pending version at a time: with several, approving them out of order
        # could publish an older one over a newer one
        if resource.resourceversion_set.filter(
            status=ResourceVersion.Status.PENDING
        ).exists():
            raise ValidationError(
                {
                    "error": "This resource already has a version waiting for review. "
                    "Wait for it to be reviewed before submitting another edit."
                }
            )
        latest = resource.resourceversion_set.order_by("-version_number").first()
        version = version_serializer.save(
            version_number=latest.version_number + 1 if latest else 1,
            status=ResourceVersion.Status.PENDING,
        )
    logger.info(
        "<ResourceVersion> User %s proposed version %s of %s",
        request.user,
        version.version_number,
        resource,
    )
    return Response(
        ResourceVersionSerializer(version).data, status=status.HTTP_201_CREATED
    )


@api_view(["GET"])
def pending_versions(request):
    """
    Endpoint: /api/library/pending/?course=<id>
    Pending versions (new resources and edits) awaiting review, oldest first.
    Coordinators of the course only.
    """
    course_id = request.query_params.get("course", "")
    if not course_id.isdigit():
        return Response(
            {"error": "'course' must be an integer id"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not Coordinator.objects.filter(user=request.user, course_id=course_id).exists():
        raise PermissionDenied("You must be a coordinator to review resources.")

    versions = ResourceVersion.objects.filter(
        status=ResourceVersion.Status.PENDING,
        resource__course_id=course_id,
        resource__archived_status=False,
    ).select_related("resource__uploader")
    return Response(
        [
            {
                "id": version.id,
                "resource_id": version.resource_id,
                "version_number": version.version_number,
                "title": version.title,
                "description": version.description,
                "file_ref": version.file_ref,
                "file_url": file_url(version.file_ref),
                "resource_type": version.resource_type,
                "timestamp": version.timestamp,
                "tags": version.resource.tags,
                # an edit's author isn't stored on the version, so this is the original uploader
                "uploader": (
                    {
                        "first_name": version.resource.uploader.first_name,
                        "last_name": version.resource.uploader.last_name,
                    }
                    if version.resource.uploader is not None
                    else None
                ),
            }
            for version in versions
        ]
    )


@api_view(["POST"])
def review_version(request, pk):
    """
    Endpoint: /api/library/versions/<pk>/review/
    Approve or reject a pending version. Approving publishes it: the resource's
    published_version_ref moves to this version, which is what GET /library/resources/ shows.
    Coordinators of the course only.

    request data:
    status - "approved" or "rejected"
    feedback (optional) - note for the submitter
    """
    version = get_object_or_404(
        ResourceVersion.objects.select_related("resource__course"), pk=pk
    )
    coordinator = Coordinator.objects.filter(
        user=request.user, course=version.resource.course
    ).first()
    if coordinator is None:
        raise PermissionDenied("You must be a coordinator to review resources.")

    decision = request.data.get("status")
    if decision not in (
        ResourceVersion.Status.APPROVED,
        ResourceVersion.Status.REJECTED,
    ):
        raise ValidationError({"status": ["Must be 'approved' or 'rejected'."]})
    feedback = request.data.get("feedback", "").strip()
    # checked here so an overlong note is a 400, not a model ValidationError 500 on save
    if len(feedback) > ResourceVersion._meta.get_field("feedback").max_length:
        raise ValidationError({"feedback": ["Keep feedback under 200 characters."]})

    with transaction.atomic():
        # Lock the resource, then re-read the version under the lock. Without this, two
        # coordinators reviewing at the same moment both see "pending" and the later save
        # wins, e.g. a version that is published but marked rejected.
        resource = LibraryResource.objects.select_for_update().get(
            pk=version.resource_id
        )
        version.refresh_from_db()
        if version.status != ResourceVersion.Status.PENDING:
            raise ValidationError(
                {"status": ["This version has already been reviewed."]}
            )
        published = resource.published_version_ref
        # approving an older version after a newer one went live would roll the resource back
        if (
            decision == ResourceVersion.Status.APPROVED
            and published is not None
            and published.version_number > version.version_number
        ):
            raise ValidationError(
                {
                    "status": [
                        "A newer version is already live; reject this one instead."
                    ]
                }
            )

        version.status = decision
        version.reviewer = coordinator
        version.feedback = feedback
        # same field the approve/reject endpoints set, so both review flows record when
        version.reviewed_at = timezone.now()
        version.save()
        if decision == ResourceVersion.Status.APPROVED:
            resource.published_version_ref = version
            resource.save()
    logger.info(
        "<ResourceVersion> Coordinator %s %s version %s of %s",
        request.user,
        decision,
        version.version_number,
        version.resource,
    )
    return Response(ResourceVersionSerializer(version).data)


@api_view(["POST"])
def archive_resource(request, pk):
    """
    Endpoint: /api/library/resources/<pk>/archive/
    Take a resource out of (or back into) the library. Archiving hides it from
    GET /library/resources/ and the pending queue but keeps its versions, so it can be undone.
    Coordinators of the course only.

    request data:
    archived (optional, default true) - false restores the resource
    """
    resource = get_object_or_404(LibraryResource, pk=pk)
    if not is_course_coordinator(request.user, resource.course):
        raise PermissionDenied("You must be a coordinator to archive resources.")

    archived = request.data.get("archived", True)
    if not isinstance(archived, bool):
        raise ValidationError({"archived": ["Must be true or false."]})

    resource.archived_status = archived
    resource.save()
    logger.info(
        "<LibraryResource> Coordinator %s set archived=%s on %s",
        request.user,
        archived,
        resource,
    )
    return Response({"id": resource.id, "archived_status": resource.archived_status})


# rejected submissions drop off the "your submissions" list after this long,
# so it doesn't grow forever
MY_SUBMISSIONS_WINDOW = timedelta(days=30)


@api_view(["GET"])
def my_submissions(request):
    """
    Endpoint: /api/library/mine/?course=<id>
    The requesting user's submissions that aren't live: pending ones, and ones rejected
    in the last 30 days along with the reviewer's feedback. Approved ones are already
    visible in the library, so they're left out.

    "Yours" means resources you uploaded: versions don't record who proposed an edit,
    so a coordinator's edit to your resource shows up here too.
    """
    course_id = request.query_params.get("course", "")
    if not course_id.isdigit():
        return Response(
            {"error": "'course' must be an integer id"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    versions = (
        ResourceVersion.objects.filter(
            resource__uploader=request.user,
            resource__course_id=course_id,
            resource__archived_status=False,
        )
        .filter(
            Q(status=ResourceVersion.Status.PENDING)
            | Q(
                status=ResourceVersion.Status.REJECTED,
                timestamp__gte=timezone.now() - MY_SUBMISSIONS_WINDOW,
            )
        )
        .select_related("resource")
        .order_by("-timestamp")
    )
    return Response(
        [
            {
                "id": version.id,
                "resource_id": version.resource_id,
                "version_number": version.version_number,
                "title": version.title,
                "description": version.description,
                "file_ref": version.file_ref,
                "file_url": file_url(version.file_ref),
                "resource_type": version.resource_type,
                "timestamp": version.timestamp,
                "tags": version.resource.tags,
                "status": version.status,
                "feedback": version.feedback,
            }
            for version in versions
        ]
    )


@api_view(["POST"])
@parser_classes([MultiPartParser])
def upload_library_file(request):
    """
    Endpoint: /api/library/uploads/
    Store a file for a resource and return the file_ref to submit it with. Uploading
    doesn't create anything in the library; the form then posts to /library/resources/
    (or /versions/), so the file still goes through review.
    Mentors and coordinators of the course only.

    form data:
    file - at most 10 MB, a pdf or image whose contents match its extension (UPLOAD_SIGNATURES)
    course - course id
    """
    upload = request.FILES.get("file")
    course_id = request.data.get("course", "")
    if upload is None:
        raise ValidationError({"file": ["Choose a file to upload."]})
    if not course_id.isdigit():
        raise ValidationError({"course": ["Must be an integer id."]})
    # same check as creating a resource, so students can't use the bucket as file hosting
    if not (
        Mentor.objects.filter(user=request.user, course_id=course_id).exists()
        or Coordinator.objects.filter(user=request.user, course_id=course_id).exists()
    ):
        raise PermissionDenied("You must be a mentor or coordinator for this course.")

    extension = os.path.splitext(upload.name)[1].lower().lstrip(".")
    if extension not in UPLOAD_SIGNATURES:
        raise ValidationError({"file": [f"Can't upload .{extension or '?'} files."]})
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError({"file": ["Files must be 10 MB or smaller."]})
    header = upload.read(8)
    upload.seek(0)  # rewind so the whole file is saved below
    if not header.startswith(UPLOAD_SIGNATURES[extension]):
        raise ValidationError(
            {"file": [f"This file isn't a valid .{extension}; it may be renamed."]}
        )

    # a random name, so uploads never overwrite each other and the user's filename
    # (which could be anything) never becomes part of the path
    name = storages["library"].save(
        f"library/{course_id}/{uuid.uuid4().hex}.{extension}", upload
    )
    logger.info("<LibraryResource> User %s uploaded %s", request.user, name)
    return Response(
        {"file_ref": UPLOAD_REF_PREFIX + name}, status=status.HTTP_201_CREATED
    )


@api_view(["GET", "POST"])
def library_tags(request):
    """
    Endpoint: /api/library/tags/?course=<id>
    GET: the course's topic tags, alphabetical; anyone can read them (for filtering).
    POST: add a tag. Coordinators of the course only, so the list stays curated.

    request data (POST): course, name
    """
    if request.method == "GET":
        course_id = request.query_params.get("course", "")
        if not course_id.isdigit():
            raise ValidationError({"course": ["Must be an integer id."]})
        return Response(
            list(LibraryTag.objects.filter(course_id=course_id).values("id", "name"))
        )

    course_id = str(request.data.get("course", ""))
    if not course_id.isdigit():
        raise ValidationError({"course": ["Must be an integer id."]})
    if not Coordinator.objects.filter(user=request.user, course_id=course_id).exists():
        raise PermissionDenied("Only coordinators can add tags.")

    # same cleanup as LibraryResourceSerializer.validate_tags, so names match what's stored
    name = str(request.data.get("name", "")).strip().lower()
    max_length = LibraryTag._meta.get_field("name").max_length
    if not name or len(name) > max_length:
        raise ValidationError({"name": [f"Tags must be 1-{max_length} characters."]})
    if WEEK_TAG.fullmatch(name):
        raise ValidationError({"name": ["Week tags are added with the week picker."]})

    try:
        # atomic so the failed insert doesn't break the request's transaction
        with transaction.atomic():
            tag = LibraryTag.objects.create(course_id=course_id, name=name)
    # ValidatingModel's full_clean catches a duplicate before the insert; IntegrityError
    # covers two coordinators adding the same tag at the same moment
    except (ModelValidationError, IntegrityError) as error:
        raise ValidationError({"name": [f'"{name}" is already a tag.']}) from error
    logger.info("<LibraryTag> Coordinator %s added tag %s", request.user, name)
    return Response({"id": tag.id, "name": tag.name}, status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
def library_tag_detail(request, pk):
    """
    Endpoint: /api/library/tags/<pk>/
    Delete a tag and take it off the course's resources, so no card shows a tag that
    can't be picked or filtered anymore. Coordinators of the course only.
    """
    tag = get_object_or_404(LibraryTag, pk=pk)
    if not is_course_coordinator(request.user, tag.course):
        raise PermissionDenied("Only coordinators can delete tags.")

    with transaction.atomic():
        tagged = LibraryResource.objects.filter(
            course=tag.course, tags__contains=[tag.name]
        )
        for resource in tagged:
            resource.tags = [t for t in resource.tags if t != tag.name]
            resource.save()
        tag.delete()
    logger.info("<LibraryTag> Coordinator %s deleted tag %s", request.user, tag.name)
    return Response(status=status.HTTP_204_NO_CONTENT)


VERSION_FIELDS = ("title", "description", "file_ref", "resource_type")
RESOURCE_FIELDS = ("category", "tags")


def _get_course_roles(user, course):
    """Return (is_mentor, is_coordinator) for the user in the given course."""
    is_mentor = Mentor.objects.filter(user=user, course=course).exists()
    is_coordinator = Coordinator.objects.filter(user=user, course=course).exists()
    return is_mentor, is_coordinator


@api_view(["PUT", "PATCH"])
def config_resource(request, pk):
    """
    Endpoint: /api/library/resources/<pk>/
    Edit a library resource.

    - Mentors may edit only resources they uploaded; coordinators may edit any
      resource in their course.
    - Changes to title/description/file_ref/resource_type never modify an
      approved version. If the latest version is pending, it is updated in
      place; otherwise (approved or rejected) a new pending version is created.
      The currently published version stays live until the new one is
      approved, so pending content is never exposed.
    - category/tags are resource-level metadata and apply immediately.
    - Only coordinators may change archived_status (archive/unarchive).
    """
    if not request.user.is_authenticated:
        raise NotAuthenticated("You must be logged in to edit a resource")

    unknown_fields = set(request.data) - set(
        VERSION_FIELDS + RESOURCE_FIELDS + ("archived_status",)
    )
    if unknown_fields:
        raise ValidationError(
            {field: ["This field cannot be edited."] for field in unknown_fields}
        )

    with transaction.atomic():
        try:
            resource = (
                LibraryResource.objects.select_for_update()
                .select_related("course")
                .get(pk=pk)
            )
        except LibraryResource.DoesNotExist:
            return Response(
                {"error": "Resource not found"}, status=status.HTTP_404_NOT_FOUND
            )

        is_mentor, is_coordinator = _get_course_roles(request.user, resource.course)
        is_owner = resource.uploader_id == request.user.id
        if not (is_coordinator or (is_mentor and is_owner)):
            raise PermissionDenied(
                "You can only edit your own submissions, unless you are a coordinator."
            )

        if "archived_status" in request.data and not is_coordinator:
            raise PermissionDenied("Only coordinators can archive resources.")
        if resource.archived_status and not is_coordinator:
            raise PermissionDenied("Archived resources cannot be edited.")

        # resource-level metadata
        resource_data = {
            field: request.data[field]
            for field in RESOURCE_FIELDS + ("archived_status",)
            if field in request.data
        }
        if resource_data:
            resource_serializer = LibraryResourceSerializer(
                resource,
                data=resource_data,
                partial=True,
                context={"request": request},
            )
            resource_serializer.is_valid(raise_exception=True)
            category = resource_serializer.validated_data.get(
                "category", resource.category
            )
            if category is not None and category.course_id != resource.course_id:
                raise ValidationError(
                    {"category": ["The category must belong to the selected course."]}
                )
            resource = resource_serializer.save()

        # version content
        version = None
        version_changes = {
            field: request.data[field]
            for field in VERSION_FIELDS
            if field in request.data
        }
        if version_changes:
            latest = (
                ResourceVersion.objects.filter(resource=resource)
                .order_by("-version_number")
                .first()
            )
            if latest is not None and latest.status == ResourceVersion.Status.PENDING:
                # still awaiting review; revise the pending submission in place
                version_serializer = ResourceVersionSerializer(
                    latest, data=version_changes, partial=True
                )
                version_serializer.is_valid(raise_exception=True)
                version = version_serializer.save()
            else:
                # approved or rejected: submit a new version for (re)approval
                version_data = {
                    field: getattr(latest, field) if latest is not None else ""
                    for field in VERSION_FIELDS
                }
                version_data.update(version_changes)
                version_data["resource"] = resource.pk
                version_serializer = ResourceVersionSerializer(data=version_data)
                version_serializer.is_valid(raise_exception=True)
                version = version_serializer.save(
                    version_number=(latest.version_number + 1) if latest else 1,
                    status=ResourceVersion.Status.PENDING,
                    reviewer=None,
                    feedback="",
                )

    response_data = {
        "resource": LibraryResourceSerializer(
            resource, context={"request": request}
        ).data,
        "version": (
            ResourceVersionSerializer(version, context={"request": request}).data
            if version is not None
            else None
        ),
    }
    return Response(response_data, status=status.HTTP_200_OK)


@api_view(["DELETE"])
def delete_resource(request, pk):
    """
    Endpoint: /api/library/resources/<pk>/
    Coordinators only. Archives the resource by default (hidden from the public
    library, but kept with its version history). Pass ?hard=true to delete the
    resource and all of its versions permanently.
    """
    if not request.user.is_authenticated:
        raise NotAuthenticated("You must be logged in to remove a resource")

    try:
        resource = LibraryResource.objects.select_related("course").get(pk=pk)
    except LibraryResource.DoesNotExist:
        return Response(
            {"error": "Resource not found"}, status=status.HTTP_404_NOT_FOUND
        )

    _, is_coordinator = _get_course_roles(request.user, resource.course)
    if not is_coordinator:
        raise PermissionDenied("Only coordinators can remove resources.")

    if request.query_params.get("hard", "").lower() in ("true", "1"):
        resource.delete()
    else:
        resource.archived_status = True
        resource.save(update_fields=["archived_status", "updated_at"])

    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
def pending(request):
    """
    Endpoint: /api/library/resources/pending/
    Returns the pending versions for every course the user coordinates,
    oldest first. Users who coordinate no courses get an empty list.
    """
    if not request.user.is_authenticated:
        raise NotAuthenticated("You must be logged in to view the review queue")

    course_ids = Coordinator.objects.filter(user=request.user).values_list(
        "course_id", flat=True
    )
    versions = ResourceVersion.objects.filter(
        status=ResourceVersion.Status.PENDING,
        resource__course_id__in=course_ids,
        resource__archived_status=False,
    ).select_related("resource")

    return Response(ResourceVersionSerializer(versions, many=True).data)


def _review_version(request, pk, new_status):
    """
    Shared by approve and reject.
    404 if the version doesn't exist, 403 unless the user coordinates its
    course, 400 if it isn't pending. Approving also publishes the version;
    rejecting leaves the published version alone.
    """
    if not request.user.is_authenticated:
        raise NotAuthenticated("You must be logged in to review resources")

    with transaction.atomic():
        try:
            version = ResourceVersion.objects.get(pk=pk)
        except ResourceVersion.DoesNotExist as error:
            raise NotFound("Version not found") from error

        resource = LibraryResource.objects.select_for_update().get(
            pk=version.resource_id
        )
        version.refresh_from_db()

        reviewer = Coordinator.objects.filter(
            user=request.user, course_id=resource.course_id
        ).first()
        if reviewer is None:
            raise PermissionDenied(
                "You must be a coordinator of this course to review resources."
            )
        if version.status != ResourceVersion.Status.PENDING:
            raise ValidationError("Only pending versions can be reviewed.")
        # same guard as review_version: don't publish an older version over a newer live one
        published = resource.published_version_ref
        if (
            new_status == ResourceVersion.Status.APPROVED
            and published is not None
            and published.version_number > version.version_number
        ):
            raise ValidationError(
                "A newer version is already live; reject this one instead."
            )

        version.status = new_status
        version.reviewer = reviewer
        version.reviewed_at = timezone.now()
        version.feedback = request.data.get("feedback", "")
        version.save()

        if new_status == ResourceVersion.Status.APPROVED:
            resource.published_version_ref = version
            resource.save()

    return Response(ResourceVersionSerializer(version).data)


@api_view(["POST"])
def approve(request, pk):
    """
    Endpoint: /api/library/versions/<pk>/approve/
    Approves a pending version and makes it the published version.
    """
    return _review_version(request, pk, ResourceVersion.Status.APPROVED)


@api_view(["POST"])
def reject(request, pk):
    """
    Endpoint: /api/library/versions/<pk>/reject/
    Body (optional): {"feedback": "..."}
    Rejects a pending version. The currently published version stays public.
    """
    return _review_version(request, pk, ResourceVersion.Status.REJECTED)
