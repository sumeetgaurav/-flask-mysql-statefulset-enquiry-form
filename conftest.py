import pytest

import app as app_module


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def no_side_effects(monkeypatch):
    """Keep route tests from touching a real database or SMTP server."""
    monkeypatch.setattr(app_module, "save_enquiry", lambda enquiry: None)
    monkeypatch.setattr(app_module, "send_enquiry_email", lambda enquiry: None)
