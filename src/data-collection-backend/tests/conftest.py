from types import SimpleNamespace

import pytest

from app.dependencies import get_current_user
from app.main import app
from app.models.user import UserRoleEnum

# Tests of the other endpoints run as an administrator without an account in the database
# (id None: records get no author). tests/test_auth.py covers logging in itself.
TEST_ADMIN = SimpleNamespace(id=None, email="test@example.com", role=UserRoleEnum.admin)


@pytest.fixture(autouse=True)
def logged_in_admin(request):
    if request.node.get_closest_marker("real_auth"):
        yield
        return
    app.dependency_overrides[get_current_user] = lambda: TEST_ADMIN
    yield
    app.dependency_overrides.pop(get_current_user, None)
