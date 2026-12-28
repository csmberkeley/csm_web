from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from ..models import Coordinator, Mentor

# shown when a user is both a mentor and a coordinator for the same course
ROLE_PRIORITY = {"Mentor": 0, "Coordinator": 1}


@api_view(["GET"])
@permission_classes([AllowAny])
def public_profiles(request):
    """
    Endpoint: /api/public/profiles/

    GET: Public profiles of everyone mentoring or coordinating a current course,
    for the CSM website's bios pages. No login needed, so only the fields the
    website shows are included (never emails or ids).

    Each entry has the same shape as the website's mentors.json:
        {
            "name": str,
            "pronouns": str,
            "details": str,   # the user's bio
            "imgUrl": str,    # full URL of the profile photo, or "" if none
            "courses": {course name in lowercase: "Mentor" | "Coordinator"}
        }
    """
    today = timezone.now().date()
    current_profiles = [
        (profile, "Mentor")
        for profile in Mentor.objects.filter(course__valid_until__gte=today)
        .select_related("user", "course")
    ] + [
        (profile, "Coordinator")
        for profile in Coordinator.objects.filter(course__valid_until__gte=today)
        .select_related("user", "course")
    ]

    profiles_by_user = {}
    for profile, role in current_profiles:
        user = profile.user
        entry = profiles_by_user.get(user.pk)
        if entry is None:
            entry = {
                "name": user.get_full_name(),
                "pronouns": user.pronouns,
                "details": user.bio,
                "imgUrl": (
                    request.build_absolute_uri(user.profile_photo.url)
                    if user.profile_photo
                    else ""
                ),
                "courses": {},
            }
            profiles_by_user[user.pk] = entry

        # a mentor has one profile per section, so the same course can appear more than once
        course = profile.course.name.lower()
        current_role = entry["courses"].get(course)
        if current_role is None or ROLE_PRIORITY[role] > ROLE_PRIORITY[current_role]:
            entry["courses"][course] = role

    response = Response(
        sorted(profiles_by_user.values(), key=lambda entry: entry["name"])
    )
    # the website is on another domain, so browsers need permission to read this
    response["Access-Control-Allow-Origin"] = "*"
    return response
