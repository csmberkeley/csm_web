import pytest
from django.contrib.admin.sites import AdminSite
from scheduler.admin import UserAdmin
from scheduler.models import User


@pytest.mark.django_db
def test_user_admin_requires_email_only_on_add(rf):
    request = rf.get("/")
    request.user = User(is_superuser=True)
    admin = UserAdmin(User, AdminSite())
    add_form = admin.get_form(request)
    data = {"username": "student"}
    assert "email" in add_form(data=data).errors
    assert add_form(data={**data, "email": "student@example.org"}).is_valid()

    existing = User.objects.create(username="existing")
    edit_form = admin.get_form(request, existing)
    assert not edit_form(instance=existing).fields["email"].required
