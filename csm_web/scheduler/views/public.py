from django.core.cache import caches
from django.utils import timezone
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    renderer_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from ..models import Mentor

# the scheduler only knows that someone mentors a course, not their title
PUBLIC_MENTOR_ROLE = "Mentor"
# other sites (the CSM website) read this from their own domain; it holds no private data
# and no login is used, so any site may read it
PUBLIC_PROFILES_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Cache-Control": "public, max-age=300",
}


class PublicProfilesThrottle(AnonRateThrottle):
    """Limit how often each visitor can request the public profiles."""

    cache = caches["throttle"]
    rate = "60/min"


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PublicProfilesThrottle])
# keys are written as the website expects; the default renderer would rewrite course names
@renderer_classes([JSONRenderer])
def public_profiles(request):
    """
    List the public profiles of mentors in current courses, for the CSM website's bios pages.

    Only mentors who have written a bio or added a photo are listed, and only their name,
    pronouns, bio, photo and courses are shared.
    """
    mentors = (
        Mentor.objects.filter(course__valid_until__gte=timezone.now().date())
        .exclude(user__bio="", user__profile_photo="")
        .select_related("user", "course")
        .order_by("user_id", "course__name")
    )

    profiles = {}
    for mentor in mentors:
        user = mentor.user
        if user.pk not in profiles:
            photo_url = ""
            if user.profile_photo:
                # in development photos are served by this site, so the link is relative
                photo_url = request.build_absolute_uri(user.profile_photo.url)
            profiles[user.pk] = {
                "name": user.get_full_name(),
                "pronouns": user.pronouns,
                "details": user.bio,
                "imgUrl": photo_url,
                "courses": {},
            }
        profiles[user.pk]["courses"][mentor.course.name.lower()] = PUBLIC_MENTOR_ROLE

    return Response(list(profiles.values()), headers=PUBLIC_PROFILES_HEADERS)
