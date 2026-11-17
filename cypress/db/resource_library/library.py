import datetime

from django.core.management import call_command
from django.utils import timezone
from scheduler.models import (
    Coordinator,
    Course,
    LibraryResource,
    Mentor,
    ResourceVersion,
    User,
)

NOW = timezone.now().astimezone(timezone.get_default_timezone())


def now_minus(days: int):
    """Get date `days` prior to now"""
    return NOW - datetime.timedelta(days=days)


def now_plus(days: int):
    """Get date `days` after now"""
    return NOW + datetime.timedelta(days=days)


def create_user(username: str, first_name: str, last_name: str):
    """Create a user who can log in with password 'pass'"""
    user = User.objects.create(
        username=username,
        email=f"{username}@berkeley.edu",
        first_name=first_name,
        last_name=last_name,
    )
    # cy.login() goes through the Django admin login, which only accepts staff users;
    # library permissions come from Mentor/Coordinator rows, so this doesn't affect the tests
    user.is_staff = True
    user.set_password("pass")
    user.save()
    return user


def create_version(resource, title, file_ref, status, version_number=1, **kwargs):
    """Create a version of a library resource"""
    return ResourceVersion.objects.create(
        resource=resource,
        version_number=version_number,
        title=title,
        file_ref=file_ref,
        resource_type=kwargs.pop("resource_type", ResourceVersion.ResourceType.FILE),
        status=status,
        **kwargs,
    )


def publish(course, uploader, title, file_ref, tags=None, **kwargs):
    """Create a library resource with an approved, published first version"""
    resource = LibraryResource.objects.create(
        course=course, uploader=uploader, tags=tags or []
    )
    version = create_version(
        resource, title, file_ref, ResourceVersion.Status.APPROVED, **kwargs
    )
    resource.published_version_ref = version
    resource.save()
    return resource


def setup_library():
    """
    CSM88 library with:
    - demo_user: coordinator
    - demo_mentor: mentor, uploader of "Python Tutor" and of a pending
      and a rejected submission
    - demo_student: no role in CSM88
    - two published resources, one pending submission, one rejected submission
    """
    call_command("createtestuser", silent=True)
    coordinator_user = User.objects.get(username="demo_user")
    mentor_user = create_user("demo_mentor", "Demo", "Mentor")
    create_user("demo_student", "Demo", "Student")

    csm88 = Course.objects.create(
        name="CSM88",
        title="Computational Structures in Data Science",
        permitted_absences=2,
        enrollment_start=now_minus(30),
        section_start=now_minus(15),
        enrollment_end=now_plus(15),
        valid_until=now_plus(30),
    )
    Coordinator.objects.create(user=coordinator_user, course=csm88)
    # no section needed: profiles include mentors without one
    Mentor.objects.create(user=mentor_user, course=csm88)

    # published, oldest first (the library lists newest first)
    publish(
        csm88,
        coordinator_user,
        "Midterm 1 review packet",
        "https://example.com/csm88/mt1-review.pdf",
        tags=["week 5"],
        description="Practice problems with a full answer key.",
        resource_type=ResourceVersion.ResourceType.PDF,
    )
    publish(
        csm88,
        mentor_user,
        "Python Tutor",
        "https://pythontutor.com",
        description="Visualize code execution step by step.",
    )

    # submissions by the mentor that aren't live
    pending = LibraryResource.objects.create(course=csm88, uploader=mentor_user)
    create_version(
        pending,
        "Tree recursion practice set",
        "https://example.com/csm88/tree-practice.pdf",
        ResourceVersion.Status.PENDING,
        description="Six extra tree problems.",
        resource_type=ResourceVersion.ResourceType.PDF,
    )
    rejected = LibraryResource.objects.create(course=csm88, uploader=mentor_user)
    create_version(
        rejected,
        "Lab 3 hints",
        "https://example.com/csm88/lab3-hints.pdf",
        ResourceVersion.Status.REJECTED,
        feedback="Already in the lab spec.",
        resource_type=ResourceVersion.ResourceType.PDF,
    )
