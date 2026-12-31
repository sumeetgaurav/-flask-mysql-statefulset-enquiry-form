import mysql.connector

VALID_FORM_DATA = {
    "name": "John Doe",
    "email": "user@example.com",
    "phone": "9876543210",
    "city": "Mumbai",
    "question": "What courses do you offer?",
}


def test_home_get_renders_form(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"DevOps Course Enquiry" in response.data
    assert b"Submit Enquiry" in response.data


def test_home_post_valid_data_redirects(client, no_side_effects):
    response = client.post("/", data=VALID_FORM_DATA)
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/thank-you")


def test_thank_you_page_renders(client):
    response = client.get("/thank-you")
    assert response.status_code == 200
    assert b"Thank you for your message!" in response.data
    assert b"Our team will revert back within 24 hrs." in response.data
    assert b'href="/"' in response.data


def test_home_post_missing_fields_returns_400(client, no_side_effects):
    response = client.post("/", data={field: "" for field in VALID_FORM_DATA})
    assert response.status_code == 400
    assert b"Please fix the highlighted fields." in response.data


def test_home_post_db_error_returns_503(client, monkeypatch):
    def raise_db_error(enquiry):
        raise mysql.connector.Error("boom")

    monkeypatch.setattr("app.save_enquiry", raise_db_error)
    response = client.post("/", data=VALID_FORM_DATA)
    assert response.status_code == 503
    assert b"Sorry, we" in response.data
    assert b"save your enquiry" in response.data


def test_validate_field_reports_error_for_empty_value(client):
    response = client.post("/validate", data={"field": "name", "value": ""})
    assert response.status_code == 200
    assert response.get_json()["error"] != ""


def test_validate_field_reports_no_error_for_valid_value(client):
    response = client.post("/validate", data={"field": "name", "value": "John Doe"})
    assert response.get_json()["error"] == ""


def test_validate_field_rejects_unknown_field(client):
    response = client.post("/validate", data={"field": "bogus", "value": "x"})
    assert response.status_code == 400
    assert response.get_json()["error"] == "Unknown field."


def test_suggest_cities_requires_two_characters(client):
    response = client.get("/cities?q=m")
    assert response.get_json() == []


def test_suggest_cities_matches_known_city(client):
    response = client.get("/cities?q=mum")
    matches = response.get_json()
    assert any("Mumbai" in match for match in matches)
