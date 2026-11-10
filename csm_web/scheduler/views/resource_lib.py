from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import (
    NotAuthenticated,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response

from ..models import Coordinator, LibraryResource, Mentor, ResourceVersion
from ..serializers import LibraryResourceSerializer, ResourceVersionSerializer
from .utils import logger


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
    if version.status != ResourceVersion.Status.PENDING:
        raise ValidationError({"status": ["This version has already been reviewed."]})
    feedback = request.data.get("feedback", "").strip()
    # checked here so an overlong note is a 400, not a model ValidationError 500 on save
    if len(feedback) > ResourceVersion._meta.get_field("feedback").max_length:
        raise ValidationError({"feedback": ["Keep feedback under 200 characters."]})

    with transaction.atomic():
        version.status = decision
        version.reviewer = coordinator
        version.feedback = feedback
        version.save()
        if decision == ResourceVersion.Status.APPROVED:
            version.resource.published_version_ref = version
            version.resource.save()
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
                "resource_type": version.resource_type,
                "timestamp": version.timestamp,
                "tags": version.resource.tags,
                "status": version.status,
                "feedback": version.feedback,
            }
            for version in versions
        ]
    )
