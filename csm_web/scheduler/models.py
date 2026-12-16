import datetime
import logging
import re

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models.fields.related_descriptors import ReverseOneToOneDescriptor
from django.dispatch import receiver
from django.utils import timezone

logger = logging.getLogger(__name__)

logger.info = logger.warning

DEFAULT_WAITLIST_CAP = 3


class DayOfWeekField(models.Field):
    DAYS = (
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    )

    description = (
        "Represents a single day of the week, ordered Monday - Sunday, backed by a"
        " Postgres enum"
    )

    def db_type(self, connection):
        return "day_of_week"


def day_to_number(day_of_week):
    """Day of week as a number; Monday = 0, Tuesday = 1, etc."""
    return DayOfWeekField.DAYS.index(day_of_week)


def week_bounds(date):
    """Compute the bounds of the week containing the date."""
    week_start = date - datetime.timedelta(days=date.weekday())
    week_end = week_start + datetime.timedelta(weeks=1)
    return week_start, week_end


class User(AbstractUser):
    priority_enrollment = models.DateTimeField(null=True, blank=True)

    def can_enroll_in_course(self, course, bypass_enrollment_time=False):
        """Determine whether this user is allowed to enroll in the given course."""
        # check restricted first
        if course.is_restricted and not self.is_whitelisted_for(course):
            return False

        is_associated = (
            self.student_set.filter(active=True, section__mentor__course=course).count()
            or self.mentor_set.filter(section__mentor__course=course).count()
        )
        if bypass_enrollment_time:
            return not is_associated

        if self.priority_enrollment:
            now = timezone.now().astimezone(timezone.get_default_timezone())
            is_valid_enrollment_time = (
                self.priority_enrollment < now < course.enrollment_end
            )
        else:
            is_valid_enrollment_time = course.is_open()
        return is_valid_enrollment_time and not is_associated

    def can_waitlist_in_course(self, course, bypass_enrollment_time=False):
        """Determine whether this user is allowed to waitlist in the given course."""
        # check restricted first
        if course.is_restricted and not self.is_whitelisted_for(course):
            return False

        if bypass_enrollment_time:
            return True

        if self.priority_enrollment:
            now = timezone.now().astimezone(timezone.get_default_timezone())
            return self.priority_enrollment < now < course.enrollment_end

        return course.is_open()

    def can_enroll_in_waitlist(self, course):
        """Determine whether this user is allowed to waitlist in the given course."""
        return (
            self.waitlistedstudent_set.filter(
                active=True, section__mentor__course=course
            ).count()
            < course.max_waitlist_enroll
        )

    def is_whitelisted_for(self, course: "Course"):
        """Determine whether this user is whitelisted for the given course."""
        return not course.is_restricted or self.whitelist.filter(pk=course.pk).exists()

    class Meta:
        indexes = (models.Index(fields=("email",)),)


class ValidatingModel(models.Model):
    """
    By default, Django models do not validate on save!
    This abstract class fixes that insanity
    """

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        abstract = True


class ReverseOneToOneOrNoneDescriptor(ReverseOneToOneDescriptor):
    def __get__(self, *args, **kwargs):
        try:
            return super().__get__(*args, **kwargs)
        except ObjectDoesNotExist:
            return None


class OneToOneOrNoneField(models.OneToOneField):
    """
    A OneToOneField that returns None if the related object does not exist
    """

    # pylint warns about an abstract method that is not implemented; this is a false warning here.
    # pylint: disable=abstract-method

    related_accessor_class = ReverseOneToOneOrNoneDescriptor


class Attendance(ValidatingModel):
    class Presence(models.TextChoices):
        PRESENT = "PR", "Present"
        UNEXCUSED_ABSENCE = "UN", "Unexcused absence"
        EXCUSED_ABSENCE = "EX", "Excused absence"

    presence = models.CharField(max_length=2, choices=Presence.choices, blank=True)
    student = models.ForeignKey("Student", on_delete=models.CASCADE)
    sectionOccurrence = models.ForeignKey("SectionOccurrence", on_delete=models.CASCADE)

    def __str__(self):
        return f"{self.sectionOccurrence.date} {self.presence} {self.student.name}"

    @property
    def section(self):
        """Retrieve the section associated with this attendance."""
        return self.student.section

    @property
    def week_start(self):
        """Retrieve the date corresonding to the beginning of the week for this attendance."""
        return week_bounds(self.sectionOccurrence.date)[0]

    class Meta:
        unique_together = ("sectionOccurrence", "student")
        ordering = ("sectionOccurrence",)
        # indexes = (models.Index(fields=("date",)),)


class SectionOccurrence(ValidatingModel):
    """
    SectionOccurrence represents an occurrence of a section and acts as an
    intermediate step between Section and Attendance. Now attendances dont
    have dates but rather are associated with Section Occurrence.
    """

    section = models.ForeignKey("Section", on_delete=models.CASCADE)
    date = models.DateField()
    word_of_the_day = models.CharField(max_length=50, blank=True)

    def __str__(self):
        return f"SectionOccurrence for {self.section} at {self.date}"

    class Meta:
        unique_together = ("section", "date")
        ordering = ("date",)


class Course(ValidatingModel):
    name = models.SlugField(max_length=16, unique_for_month="enrollment_start")
    title = models.CharField(max_length=100)
    valid_until = models.DateField()
    section_start = models.DateField()
    enrollment_start = models.DateTimeField()
    enrollment_end = models.DateTimeField()
    permitted_absences = models.PositiveSmallIntegerField()
    # time limit fdocor wotd submission;
    # section occurrence date + day limit, rounded to EOD
    word_of_the_day_limit = models.DurationField(null=True, blank=True)
    is_restricted = models.BooleanField(default=False)
    whitelist = models.ManyToManyField("User", blank=True, related_name="whitelist")
    max_waitlist_enroll = models.PositiveSmallIntegerField(default=DEFAULT_WAITLIST_CAP)

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if (
            self.section_start
            <= self.enrollment_start.date()  # pylint: disable=no-member
        ):
            raise ValidationError("section_start must be after enrollment_start")
        if self.enrollment_end <= self.enrollment_start:
            raise ValidationError("enrollment_end must be after enrollment_start")
        if self.valid_until < self.enrollment_end.date():  # pylint: disable=no-member
            raise ValidationError("valid_until must be after enrollment_end")

        # check word of the day limit is in days
        if (
            isinstance(self.word_of_the_day_limit, datetime.timedelta)
            and self.word_of_the_day_limit.seconds > 0  # pylint: disable=no-member
        ):
            raise ValidationError("word of the day limit must be in days")

    def is_open(self):
        """Determine whether the course is open for enrollment."""
        now = timezone.now().astimezone(timezone.get_default_timezone())
        return self.enrollment_start < now < self.enrollment_end

    def is_coordinator(self, user):
        """
        Returns boolean
        - True if is coord
        - False if is not coord
        """
        return self.coordinator_set.filter(user=user).exists()


class Profile(ValidatingModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    # all students, mentors, and coords should have a field for course
    course = models.ForeignKey(Course, on_delete=models.CASCADE)

    @property
    def name(self):
        """Retrieve the user's full name."""
        return self.user.get_full_name()

    def __str__(self):
        return f"{self.name} ({self.course.name})"

    class Meta:
        abstract = True


class WaitlistedStudent(Profile):
    """
    Represents a given "instance" of a waitlisted student. Every section in which a student enrolls
    on the waitlist should have a new WaitlistedStudent profile.
    """

    section = models.ForeignKey(
        "Section", on_delete=models.CASCADE, related_name="waitlist_set"
    )
    active = models.BooleanField(
        default=True, help_text="An inactive student is a dropped student."
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    position = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Manual position on the waitlist. Lower numbers have higher priority."
        ),
    )

    class Meta:
        ordering = ["position", "timestamp"]

    def save(self, *args, **kwargs):
        if self.active and self.position is None:
            max_pos = (
                WaitlistedStudent.objects.filter(section=self.section, active=True)
                .exclude(pk=self.pk)
                .order_by("-position")
                .values_list("position", flat=True)
                .first()
            )
            self.position = (max_pos or 0) + 1

        super().save(*args, **kwargs)


class Student(Profile):
    """
    Represents a given "instance" of a student. Every section in which a student enrolls should
    have a new Student profile.
    """

    section = models.ForeignKey(
        "Section", on_delete=models.CASCADE, related_name="students"
    )
    active = models.BooleanField(
        default=True, help_text="An inactive student is a dropped student."
    )
    banned = models.BooleanField(
        default=False,
        help_text=(
            "A banned student cannot enroll in another section for the course they are"
            " banned from"
        ),
    )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Create an attendance for this week for the student if their section
        # hasn't already been held this week and no attendance for this week already exists.
        now = timezone.now().astimezone(timezone.get_default_timezone())
        week_start = week_bounds(now.date())[0]
        for spacetime in self.section.spacetimes.all():
            section_day_num = day_to_number(spacetime.day_of_week)
            section_already_held = section_day_num < now.weekday() or (
                section_day_num == now.weekday() and spacetime.start_time < now.time()
            )
            course = self.course
            if (
                self.active
                and course.section_start <= now.date() < course.valid_until
                and not section_already_held
                and not self.attendance_set.filter(
                    sectionOccurrence__date=week_start
                    + datetime.timedelta(days=section_day_num)
                ).exists()
            ):
                if settings.DJANGO_ENV != settings.DEVELOPMENT:
                    logger.info(
                        "<SectionOccurrence> SO automatically created for student"
                        " %s in course %s for date %s",
                        self.user.email,
                        course.name,
                        now.date(),
                    )
                    logger.info(
                        "<Attendance> Attendance automatically created for student"
                        " %s in course %s for date %s",
                        self.user.email,
                        course.name,
                        now.date(),
                    )
                so_qs = SectionOccurrence.objects.filter(
                    section=self.section,
                    date=week_start + datetime.timedelta(days=section_day_num),
                )
                if not so_qs.exists():
                    so = SectionOccurrence.objects.create(
                        section=self.section,
                        date=week_start + datetime.timedelta(days=section_day_num),
                    )
                else:
                    so = so_qs.get()
                Attendance.objects.create(student=self, sectionOccurrence=so)

    def clean(self):
        super().clean()
        # pylint is unable to recognize the reverse accessor in the OneToOneOrNoneField
        if self.section.mentor.course != self.course:  # pylint: disable=no-member
            # ensure consistency with two course fields
            raise ValidationError(
                "Student must be associated with the same course as the section they"
                " are in."
            )

    class Meta:
        unique_together = ("user", "section")


class Mentor(Profile):
    """
    Represents a given "instance" of a mentor. Every section a mentor teaches in every course should
    have a new Mentor profile.
    """

    family = models.CharField(max_length=100, blank=True)


class Coordinator(Profile):
    """
    This profile is used to allow coordinators to access the admin page.
    """

    def save(self, *args, **kwargs):
        self.user.is_staff = True
        self.user.save()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.course.name})"

    class Meta:
        unique_together = ("user", "course")


class Section(ValidatingModel):
    # course = models.ForeignKey(Course, on_delete=models.CASCADE)
    active = models.BooleanField(default=True, db_index=True)
    capacity = models.PositiveSmallIntegerField()
    waitlist_capacity = models.PositiveSmallIntegerField(default=DEFAULT_WAITLIST_CAP)
    mentor = OneToOneOrNoneField(
        Mentor, on_delete=models.CASCADE, blank=True, null=True
    )
    description = models.CharField(
        max_length=100,
        blank=True,
        help_text=(
            'A brief note to add some extra information about the section, e.g. "EOP"'
            ' or "early start".'
        ),
    )

    @property
    def day_time(self):
        """Get the day and time string for the first spacetime of this section."""
        day_time = self.spacetimes.first()  # pylint: disable=no-member
        if day_time:
            return (
                f"{day_time.day_of_week[:3]} {day_time.start_time.strftime('%I:%M%p')}"
            )
        return None

    # @functional.cached_property
    # def course(self):
    #     return self.mentor.course

    @property
    def current_student_count(self):
        """Query the number of students currently enrolled in this section."""
        return self.students.filter(active=True).count()

    @property
    def current_waitlist_count(self):
        """Query the number of waitlisted students currently enrolled in this section."""
        return WaitlistedStudent.objects.filter(active=True, section=self).count()

    @property
    def is_waitlist_full(self):
        """Returns whether waitlist is open"""
        return self.current_waitlist_count >= self.waitlist_capacity

    @property
    def is_section_full(self):
        """Returns whether section capacity is open"""
        return self.current_student_count >= self.capacity

    def delete(self, *args, **kwargs):
        if self.current_student_count and not kwargs.get("force"):
            raise models.ProtectedError(
                "Cannot delete section with enrolled students", self
            )
        kwargs.pop("force", None)
        super().delete(*args, **kwargs)

    def clean(self):
        super().clean()
        # Checking self.pk is checking if this is a creation (as opposed to an update)
        # We can't possibly have spacetimes at creation time (because it's a foreign-key field),
        # so we only validate this on updates
        if self.pk and not self.spacetimes.exists():
            raise ValidationError("Section must have at least one Spacetime")

    def __str__(self):
        # pylint is unable to recognize the reverse accessor in the OneToOneOrNoneField
        course_name = self.mentor.course.name  # pylint: disable=no-member
        enrolled_count = self.current_student_count
        capacity = self.capacity
        mentor_name = "(no mentor)" if not self.mentor else self.mentor.name
        spacetimes = "|".join(map(str, self.spacetimes.all()))

        return (
            f"{course_name} section ({enrolled_count}/{capacity}, {mentor_name},"
            f" {spacetimes})"
        )


def worksheet_path(instance, filename):
    """Compute the full worksheet path for a worksheet file."""
    # file will be uploaded to MEDIA_ROOT/<course_name>/<filename>
    course_name = str(instance.resource.course.name).replace(" ", "")
    return f"resources/{course_name}/{filename}"


class Resource(ValidatingModel):
    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    week_num = models.PositiveSmallIntegerField()
    date = models.DateField()
    topics = models.CharField(blank=True, max_length=100)

    class Meta:
        ordering = ["week_num"]

    def clean(self):
        super().clean()
        if (
            self.course_id
            and Course.objects.filter(pk=self.course_id, is_restricted=True).exists()
        ):
            raise ValidationError(
                {
                    "course": (
                        "Resources currently cannot be associated with a restricted course."
                    )
                }
            )


class ResourceCategory(ValidatingModel):
    name = models.CharField(max_length=100)
    description = models.CharField(
        blank=True,
        max_length=260,
        help_text="A description for this resource category.",
    )
    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "name"],
                name="unique_resource_category_name_per_course",
            )
        ]

    def clean(self):
        super().clean()
        if (
            self.course_id
            and Course.objects.filter(pk=self.course_id, is_restricted=True).exists()
        ):
            raise ValidationError(
                {
                    "course": (
                        "Resources currently cannot be associated with a restricted course."
                    )
                }
            )


class LibraryResource(ValidatingModel):
    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    category = models.ForeignKey(
        "ResourceCategory", on_delete=models.SET_NULL, null=True, blank=True
    )
    published_version_ref = models.ForeignKey(
        "ResourceVersion", on_delete=models.SET_NULL, null=True, blank=True
    )
    archived_status = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    tags = ArrayField(models.CharField(max_length=20), default=list, blank=True)

    class Meta:
        ordering = ["updated_at", "created_at"]

    def clean(self):
        super().clean()
        if (
            self.course_id
            and Course.objects.filter(pk=self.course_id, is_restricted=True).exists()
        ):
            raise ValidationError(
                {
                    "course": (
                        "Resources currently cannot be associated with a restricted course."
                    )
                }
            )
        if self.category_id is not None and self.course_id is not None:
            category_course_id = (
                ResourceCategory.objects.filter(pk=self.category_id)
                .values_list("course_id", flat=True)
                .first()
            )
            course_exists = Course.objects.filter(pk=self.course_id).exists()
            if (
                category_course_id is not None
                and course_exists
                and category_course_id != self.course_id
            ):
                raise ValidationError(
                    {
                        "category": (
                            "The category and the resource must belong to the same course."
                        )
                    }
                )


class LibraryTag(ValidatingModel):
    """
    A topic tag a course's coordinators allow on its library resources (e.g. "recursion").
    Resources store tag names in LibraryResource.tags; this table is the allowed list, so
    mentors pick from it instead of typing free text. "week N" tags are separate and
    always allowed.
    """

    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    # matches the max_length of LibraryResource.tags entries
    name = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "name"], name="unique_library_tag_per_course"
            )
        ]


class ResourceVersion(ValidatingModel):
    class ResourceType(models.TextChoices):
        PDF = "pdf"
        FILE = "file"

    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"

    resource = models.ForeignKey(LibraryResource, on_delete=models.CASCADE)
    version_number = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(blank=True, max_length=100)
    description = models.CharField(blank=True, max_length=260)
    file_ref = models.CharField(blank=True, max_length=300)
    resource_type = models.CharField(max_length=20, choices=ResourceType.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    reviewer = models.ForeignKey(
        "Coordinator", on_delete=models.SET_NULL, null=True, blank=True
    )
    feedback = models.CharField(max_length=200, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["resource", "version_number"],
                name="unique_version_number_per_resource",
            )
        ]

    def clean(self):
        super().clean()
        if (
            self.resource_id
            and LibraryResource.objects.filter(
                pk=self.resource_id, course__is_restricted=True
            ).exists()
        ):
            raise ValidationError(
                {
                    "resource": (
                        "Resources currently cannot be associated with a restricted course."
                    )
                }
            )


class Link(ValidatingModel):
    resource = models.ForeignKey(Resource, on_delete=models.CASCADE)
    name = models.CharField(max_length=200)
    url = models.URLField(max_length=255)


class Worksheet(ValidatingModel):
    resource = models.ForeignKey(Resource, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    worksheet_file = models.FileField(blank=True, upload_to=worksheet_path)
    solution_file = models.FileField(blank=True, upload_to=worksheet_path)


@receiver(models.signals.post_delete, sender=Worksheet)
def auto_delete_file_on_delete(instance, **kwargs):
    """
    Deletes file from filesystem when corresponding
    `Worksheet` object is deleted.
    """
    if instance.worksheet_file:
        instance.worksheet_file.delete(save=False)
    if instance.solution_file:
        instance.solution_file.delete(save=False)


@receiver(models.signals.pre_save, sender=Worksheet)
def auto_delete_file_on_change(instance, **kwargs):
    """
    Deletes old file from filesystem when corresponding
    `Worksheet` object is updated with a new file.
    """
    if not instance.pk:
        return

    db_obj = Worksheet.objects.get(pk=instance.pk)
    exists = True
    try:
        old_file = db_obj.worksheet_file
    except Worksheet.DoesNotExist:
        exists = False

    if exists:
        new_file = instance.worksheet_file
        if old_file != new_file:
            db_obj.worksheet_file.delete(save=False)

    exists = True
    try:
        old_file = db_obj.solution_file
    except Worksheet.DoesNotExist:
        exists = False

    if exists:
        new_file = instance.solution_file
        if old_file != new_file:
            db_obj.solution_file.delete(save=False)


class Spacetime(ValidatingModel):
    SPACE_REDUCE_REGEX = re.compile(r"\s+")

    location = models.CharField(max_length=200)
    start_time = models.TimeField()
    duration = models.DurationField()
    day_of_week = DayOfWeekField()
    section = models.ForeignKey(
        Section,
        on_delete=models.CASCADE,
        related_name="spacetimes",
        null=True,
        blank=True,
    )

    @property
    def override(self):
        """Retrieve the override for this spacetime if it exists."""
        # pylint is unable to recognize the reverse accessor
        # pylint: disable=no-member
        return (
            self._override
            if (hasattr(self, "_override") and not self._override.is_expired())
            else None
        )

    @property
    def end_time(self):
        """Retrieve the end time for this spacetime."""
        # Time does not support addition/subtraction,
        # so we have to create a datetime wrapper over start_time to add it to duration
        return (
            datetime.datetime(
                year=1,
                day=1,
                month=1,
                hour=self.start_time.hour,  # pylint: disable=no-member
                minute=self.start_time.minute,  # pylint: disable=no-member
                second=self.start_time.second,  # pylint: disable=no-member
            )
            + self.duration
        ).time()

    def day_number(self):
        """Retrieve the day number corresponding to the day of week for this spacetime."""
        return day_to_number(self.day_of_week)

    def __str__(self):
        formatted_time = self.start_time.strftime(  # pylint: disable=no-member
            "%I:%M %p"
        )
        num_minutes = int(
            self.duration.total_seconds() // 60  # pylint: disable=no-member
        )
        return (
            f"{self.location} {self.day_of_week} {formatted_time} for {num_minutes} min"
        )

    def save(self, *args, **kwargs):
        self.location = re.sub(self.SPACE_REDUCE_REGEX, " ", self.location).strip()
        super().save(*args, **kwargs)


class Override(ValidatingModel):
    # related_name='+' means Django does not create the reverse relation
    spacetime = models.OneToOneField(
        Spacetime, on_delete=models.CASCADE, related_name="+"
    )
    overriden_spacetime = models.OneToOneField(
        Spacetime, related_name="_override", on_delete=models.CASCADE
    )
    date = models.DateField()

    def clean(self):
        super().clean()
        if self.spacetime == self.overriden_spacetime:
            raise ValidationError("A spacetime cannot override itself")
        # pylint: disable=no-member
        if self.spacetime.day_of_week != self.date.strftime("%A"):
            # pylint: enable=no-member
            raise ValidationError(
                "Day of week of spacetime and day of week of date do not match"
            )

    def is_expired(self):
        """Determine whether this override for the spacetime is expired."""
        now = timezone.now().astimezone(timezone.get_default_timezone())
        return self.date < now.date()

    def __str__(self):
        return f"Override for {self.overriden_spacetime.section} : {self.spacetime}"


class Matcher(ValidatingModel):
    course = OneToOneOrNoneField(
        Course, on_delete=models.CASCADE, blank=True, null=True
    )
    """
    Serialized assignment of mentors to times.
    [{mentor: int, slot: int, section: {capacity: int, description: str}}, ...]
    """
    assignment = models.JSONField(default=dict, blank=True)
    is_open = models.BooleanField(default=False)

    active = models.BooleanField(default=True)


class MatcherSlot(ValidatingModel):
    matcher = models.ForeignKey(Matcher, on_delete=models.CASCADE)
    """
    Serialized times of the form:
    [{"day", "startTime", "endTime"}, ...]
    Time is in hh:mm 24-hour format
    """
    times = models.JSONField()
    min_mentors = models.PositiveSmallIntegerField()
    max_mentors = models.PositiveSmallIntegerField()
    description = models.TextField(default="", blank=True)

    def clean(self):
        super().clean()
        if self.min_mentors > self.max_mentors:
            raise ValidationError("Min mentors cannot be greater than max mentors")

    class Meta:
        unique_together = ("matcher", "times")


class MatcherPreference(ValidatingModel):
    slot = models.ForeignKey(MatcherSlot, on_delete=models.CASCADE)
    mentor = models.ForeignKey(Mentor, on_delete=models.CASCADE)
    preference = models.PositiveSmallIntegerField()

    class Meta:
        unique_together = ("slot", "mentor")
