from django.db import transaction
from django.db.models import Count, Q
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from scheduler.serializers import CoordMentorSerializer, CoordStudentSerializer
from scheduler.views.utils import get_object_or_error

from ..models import Course, Mentor, Section, Student


@api_view(["GET"])
def view_students(request, pk=None):
    """
    Endpoint: /coord/<course id: int>/student/
    pk = course id

    GET: view all students in course
    """

    is_coord = bool(
        get_object_or_error(Course.objects, pk=pk)
        .coordinator_set.filter(user=request.user)
        .count()
    )
    if not is_coord:
        raise PermissionDenied(
            "You do not have permission to view the coordinator view."
        )

    students = (
        Student.objects.filter(active=True, section__active=True, course=pk)
        .select_related("user", "section__mentor__user")
        .prefetch_related("section__spacetimes")
        .annotate(
            num_unexcused_annotation=Count(
                "attendance", filter=Q(attendance__presence="UN")
            )
        )
        .order_by("user__first_name")
    )

    return Response(CoordStudentSerializer(students, many=True).data)


@api_view(["GET"])
def view_mentors(request, pk=None):
    """
    Endpoint: /coord/<course id: int>/mentor/
    pk= course id

    GET: view all mentors in course
    """

    is_coord = bool(
        get_object_or_error(Course.objects, pk=pk)
        .coordinator_set.filter(user=request.user)
        .count()
    )
    if not is_coord:
        raise PermissionDenied(
            "You do not have permission to view the coordinator view."
        )

    mentors = (
        Mentor.objects.filter(course=pk, section__active=True)
        .select_related("user", "section")
        .prefetch_related("section__spacetimes")
        .annotate(
            num_students_annotation=Count(
                "section__students", filter=Q(section__students__active=True)
            )
        )
        .order_by("user__first_name")
    )
    return Response(CoordMentorSerializer(mentors, many=True).data)


@api_view(["DELETE"])
def delete_section(request, pk):
    """
    Endpoint: /coord/<section id: int>/section
    pk = section id

    Archive a section while preserving its enrollment and attendance history.
    """
    section = get_object_or_error(Section.objects, pk=pk, active=True)
    is_coord = bool(
        section.mentor.course.coordinator_set.filter(user=request.user).count()
    )
    if not is_coord:
        raise PermissionDenied(
            "You do not have permission to view the coordinator view."
        )

    with transaction.atomic():
        section.active = False
        section.save(update_fields=["active"])
        # unenroll students so they can join other sections; history is kept
        section.students.filter(active=True).update(active=False)
        section.waitlist_set.filter(active=True).update(active=False)
    return Response(status=204)
