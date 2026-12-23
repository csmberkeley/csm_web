"""Tests for dropping students from the coordinator interface."""

import pytest
from scheduler.factories import (
    CoordinatorFactory,
    CourseFactory,
    MentorFactory,
    SectionFactory,
    StudentFactory,
    UserFactory,
)
from scheduler.models import Student, WaitlistedStudent
from scheduler.views import student as student_views


@pytest.fixture(name="section")
def fixture_section(db):  # pylint: disable=unused-argument
    """Full section with two students."""
    course = CourseFactory.create()
    mentor = MentorFactory.create(course=course, user=UserFactory.create())
    section = SectionFactory.create(mentor=mentor, capacity=2, waitlist_capacity=3)
    for user in UserFactory.create_batch(2):
        StudentFactory.create(user=user, course=course, section=section)
    return section


def login_coordinator(client, course):
    """Log in as a new coordinator of the given course."""
    user = UserFactory.create()
    CoordinatorFactory.create(user=user, course=course)
    client.force_login(user)


def drop(client, student):
    """Drop a student with the same request as the coordinator interface."""
    section_id = student.section_id  # section when the list was loaded
    return client.patch(
        f"/api/students/{student.pk}/drop/",
        {"section": section_id, "banned": False, "blacklisted": False},
        content_type="application/json",
    )


def listed_ids(client, course):
    """Get the ids of all students listed in the coordinator interface."""
    response = client.get(f"/api/coord/{course.pk}/students/")
    assert response.status_code == 200
    return {student["id"] for student in response.json()}


def test_drop_only_affects_selected_student(client, section):
    """The dropped student leaves the list, and is kept as an inactive student."""
    course = section.mentor.course
    dropped, other = section.students.all()
    login_coordinator(client, course)
    assert listed_ids(client, course) == {dropped.pk, other.pk}

    assert drop(client, dropped).status_code == 204

    assert listed_ids(client, course) == {other.pk}
    dropped.refresh_from_db()
    other.refresh_from_db()
    assert not dropped.active
    assert not dropped.banned
    assert other.active


def test_drop_multiple_enrolls_from_waitlist(client, section):
    """Each drop enrolls the next waitlisted student."""
    course = section.mentor.course
    login_coordinator(client, course)
    waitlisted_users = UserFactory.create_batch(2)
    for user in waitlisted_users:
        WaitlistedStudent.objects.create(user=user, course=course, section=section)

    for student in list(section.students.all()):
        assert drop(client, student).status_code == 204

    enrolled = Student.objects.filter(section=section, active=True)
    assert {student.user for student in enrolled} == set(waitlisted_users)


def test_drop_does_not_follow_student_to_new_section(client, section):
    """
    Given two students selected to be dropped, one waitlisted for the other's section,
    When the first drop moves the second student into that section,
    Then the second drop is rejected, since it was confirmed for their old section.
    """
    course = section.mentor.course
    first = section.students.first()
    other_section = SectionFactory.create(
        mentor=MentorFactory.create(course=course, user=UserFactory.create()),
        capacity=2,
    )
    second = StudentFactory.create(
        user=UserFactory.create(), course=course, section=other_section
    )
    WaitlistedStudent.objects.create(user=second.user, course=course, section=section)
    login_coordinator(client, course)

    assert drop(client, first).status_code == 204
    # still has the old section, as in the list that was loaded before dropping
    assert second.section == other_section
    assert drop(client, second).status_code == 409

    second.refresh_from_db()
    assert second.active
    assert second.section == section


def test_drop_removes_student_from_waitlists(client, section):
    """
    Given two students selected to be dropped, the first waitlisted for the second's section,
    When both are dropped,
    Then the open spot from the second drop does not enroll the first student again.
    """
    course = section.mentor.course
    second, _ = section.students.all()
    other_section = SectionFactory.create(
        mentor=MentorFactory.create(course=course, user=UserFactory.create()),
        capacity=2,
    )
    first = StudentFactory.create(
        user=UserFactory.create(), course=course, section=other_section
    )
    next_user = UserFactory.create()
    for user in (first.user, next_user):
        WaitlistedStudent.objects.create(user=user, course=course, section=section)
    login_coordinator(client, course)

    assert drop(client, first).status_code == 204
    assert drop(client, second).status_code == 204

    first.refresh_from_db()
    assert not first.active
    # the spot goes to the next student on the waitlist instead
    assert section.students.filter(user=next_user, active=True).exists()


def test_student_dropping_themselves_stays_on_waitlists(client, section):
    """Only coordinators remove a student from the course's waitlists."""
    course = section.mentor.course
    student = section.students.first()
    other_section = SectionFactory.create(
        mentor=MentorFactory.create(course=course, user=UserFactory.create())
    )
    waitlisted = WaitlistedStudent.objects.create(
        user=student.user, course=course, section=other_section
    )
    client.force_login(student.user)
    assert drop(client, student).status_code == 204
    waitlisted.refresh_from_db()
    assert waitlisted.active


@pytest.mark.parametrize("list_name", ["students", "mentors"])
def test_list_queries_do_not_scale_with_people(
    client, section, list_name, django_assert_max_num_queries
):
    """Loading the lists takes the same number of queries for large courses."""
    course = section.mentor.course
    for _ in range(5):
        new_section = SectionFactory.create(
            mentor=MentorFactory.create(course=course, user=UserFactory.create())
        )
        for user in UserFactory.create_batch(3):
            StudentFactory.create(user=user, course=course, section=new_section)
    login_coordinator(client, course)
    with django_assert_max_num_queries(10):
        response = client.get(f"/api/coord/{course.pk}/{list_name}/")
    assert len(response.json()) == (17 if list_name == "students" else 6)


@pytest.mark.parametrize(
    "change, status_code", [("move", 409), ("drop", 403)], ids=["moved", "dropped"]
)
def test_drop_checks_latest_student(client, section, monkeypatch, change, status_code):
    """
    Given another request changes the student right after this request loads them,
    Then the drop is rejected, and the other change is not overwritten.
    """
    course = section.mentor.course
    student = section.students.first()
    new_section = SectionFactory.create(
        mentor=MentorFactory.create(course=course, user=UserFactory.create())
    )
    changes = {"section": new_section} if change == "move" else {"active": False}
    login_coordinator(client, course)
    original = student_views.get_object_or_error

    def load_then_change(*args, **kwargs):
        loaded = original(*args, **kwargs)
        Student.objects.filter(pk=loaded.pk).update(**changes)
        return loaded

    monkeypatch.setattr(student_views, "get_object_or_error", load_then_change)
    assert drop(client, student).status_code == status_code

    student.refresh_from_db()
    assert student.active == (change == "move")
    assert student.section == (new_section if change == "move" else section)


def test_drop_without_section(client, section):
    """The section is optional, since other pages do not send it."""
    student = section.students.first()
    login_coordinator(client, section.mentor.course)
    response = client.patch(
        f"/api/students/{student.pk}/drop/", {}, content_type="application/json"
    )
    assert response.status_code == 204


def test_drop_already_dropped_student(client, section):
    """Dropping a student twice is an error, which the interface reports."""
    student = section.students.first()
    login_coordinator(client, section.mentor.course)
    assert drop(client, student).status_code == 204
    assert drop(client, student).status_code == 403


def test_coordinator_of_other_course_cannot_drop(client, section):
    """Coordinators can only list and drop students in their own course."""
    student = section.students.first()
    login_coordinator(client, CourseFactory.create())

    assert drop(client, student).status_code == 403
    assert (
        client.get(f"/api/coord/{section.mentor.course.pk}/students/").status_code
        == 403
    )
    student.refresh_from_db()
    assert student.active
