# AI-generated code (ChatGPT).
import pytest

from app import create_app
from tests.fake_auth import FakeAuthClient


@pytest.fixture
def client():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test",
        "SUPABASE_CLIENT": FakeAuthClient(),
        "DATABASE_URL": None,
    })
    return app.test_client()


def test_help_page_opens_without_login_or_database(client):
    response = client.get("/help")

    assert response.status_code == 200
    assert b"<h1>Help</h1>" in response.data
    assert b"Record work" in response.data
    assert b"Done today" in response.data
    assert b"Done earlier" in response.data


def test_home_page_has_help_link_when_logged_out(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b'href="/help">Help</a>' in response.data


def test_help_page_keeps_navigation_when_logged_in(client):
    with client.session_transaction() as session:
        session["user_id"] = "1"

    response = client.get("/help")

    assert response.status_code == 200
    assert b'href="/help">Help</a>' in response.data
    assert b"Daily Plan" in response.data
    assert b"Log out" in response.data
