from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(r"courses", views.CourseViewSet, basename="course")
router.register(r"sections", views.SectionViewSet, basename="section")
router.register(r"students", views.StudentViewSet, basename="student")
router.register(r"profiles", views.ProfileViewSet, basename="profile")
router.register(r"spacetimes", views.SpacetimeViewSet, basename="spacetime")
router.register(r"users", views.UserViewSet, basename="user")
router.register(r"resources", views.ResourceViewSet, basename="resource")
router.register(
    r"library/categories", views.ResourceCategoryViewSet, basename="library-category"
)

urlpatterns = router.urls

urlpatterns += [
    path("userinfo/", views.userinfo, name="userinfo"),
    path("matcher/active/", views.matcher.active),
    path("matcher/<int:pk>/slots/", views.matcher.slots),
    path("matcher/<int:pk>/preferences/", views.matcher.preferences),
    path("matcher/<int:pk>/assignment/", views.matcher.assignment),
    path("matcher/<int:pk>/mentors/", views.matcher.mentors),
    path("matcher/<int:pk>/configure/", views.matcher.configure),
    path("matcher/<int:pk>/create/", views.matcher.create),
    path("waitlist/<int:pk>/add/", views.waitlistedStudent.add),
    path("waitlist/<int:pk>/drop/", views.waitlistedStudent.drop),
    path("waitlist/<int:pk>/", views.waitlistedStudent.view),
    path("waitlist/<int:pk>/coordadd/", views.waitlistedStudent.add_by_coord),
    path(
        "waitlist/<int:pk>/count_waitlist/",
        views.waitlistedStudent.count_waitlist,
    ),
    path(
        "waitlist/<int:pk>/position/",
        views.waitlistedStudent.position,
    ),
    path("coord/<int:pk>/students/", views.coord.view_students),
    path("coord/<int:pk>/mentors/", views.coord.view_mentors),
    path("coord/<int:pk>/section/", views.coord.delete_section),
    path("export/", views.export_data),
    path(
        "library/resources/",
        views.resource_lib.library_resources,
        name="library-resources",
    ),
    path(
        "library/resources/<int:pk>/versions/",
        views.resource_lib.library_resource_versions,
    ),
    path("library/pending/", views.resource_lib.pending_versions),
    path("library/mine/", views.resource_lib.my_submissions),
    path("library/uploads/", views.resource_lib.upload_library_file),
    path("library/tags/", views.resource_lib.library_tags),
    path("library/tags/<int:pk>/", views.resource_lib.library_tag_detail),
    path(
        "library/resources/<int:pk>/archive/",
        views.resource_lib.archive_resource,
    ),
    path("library/versions/<int:pk>/review/", views.resource_lib.review_version),
    path(
        "library/resources/pending/", views.resource_lib.pending, name="library-pending"
    ),
    path(
        "library/versions/<int:pk>/approve/",
        views.resource_lib.approve,
        name="library-approve",
    ),
    path(
        "library/versions/<int:pk>/reject/",
        views.resource_lib.reject,
        name="library-reject",
    ),
]
