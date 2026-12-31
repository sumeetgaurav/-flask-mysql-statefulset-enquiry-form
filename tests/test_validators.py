from app import (
    normalise,
    validate_city,
    validate_email_address,
    validate_name,
    validate_phone,
    validate_question,
)


def test_normalise_strips_accents_case_and_spaces():
    assert normalise("São  Paulo") == "sao paulo"


def test_normalise_collapses_internal_whitespace():
    assert normalise("  New   York  ") == "new york"


def test_validate_name_accepts_plain_name():
    value, error = validate_name("John Doe")
    assert value == "John Doe"
    assert error == ""


def test_validate_name_accepts_hyphen_and_apostrophe():
    value, error = validate_name("Jean-Luc O'Brien")
    assert error == ""
    assert value == "Jean-Luc O'Brien"


def test_validate_name_rejects_empty():
    _, error = validate_name("")
    assert error == "Please enter your name."


def test_validate_name_rejects_digits():
    _, error = validate_name("John3")
    assert error == "Name cannot contain numbers."


def test_validate_name_rejects_single_letter():
    _, error = validate_name("A")
    assert error == "Please enter your full name."


def test_validate_name_rejects_too_long():
    _, error = validate_name("A" * 101 + " B")
    assert error == "Name must be 100 characters or fewer."


def test_validate_email_accepts_valid_address():
    value, error = validate_email_address("user@example.com")
    assert error == ""
    assert value == "user@example.com"


def test_validate_email_rejects_empty():
    _, error = validate_email_address("")
    assert error == "Please enter your email."


def test_validate_email_rejects_malformed_address():
    _, error = validate_email_address("not-an-email")
    assert error != ""


def test_validate_phone_accepts_number_without_country_code():
    value, error = validate_phone("9876543210")
    assert error == ""
    assert value == "+919876543210"


def test_validate_phone_accepts_number_with_explicit_country_code():
    value, error = validate_phone("+91 98765 43210")
    assert error == ""
    assert value == "+919876543210"


def test_validate_phone_rejects_empty():
    _, error = validate_phone("")
    assert error == "Please enter your phone number."


def test_validate_phone_rejects_garbage():
    _, error = validate_phone("not a phone number")
    assert error != ""


def test_validate_city_accepts_known_city():
    value, error = validate_city("Mumbai")
    assert error == ""
    assert value == "Mumbai"


def test_validate_city_accepts_city_with_country_suffix():
    _, error = validate_city("Mumbai, India")
    assert error == ""


def test_validate_city_rejects_empty():
    _, error = validate_city("")
    assert error == "Please enter your city."


def test_validate_city_rejects_unknown_city():
    _, error = validate_city("Thisisnotarealcityname123")
    assert error != ""


def test_validate_question_accepts_normal_text():
    value, error = validate_question("What courses do you offer?")
    assert error == ""
    assert value == "What courses do you offer?"


def test_validate_question_normalises_crlf_line_breaks():
    value, error = validate_question("line1\r\nline2")
    assert error == ""
    assert value == "line1\nline2"


def test_validate_question_rejects_empty():
    _, error = validate_question("   ")
    assert error == "Please enter your question."


def test_validate_question_rejects_too_long():
    _, error = validate_question("x" * 2001)
    assert error == "Question must be 2000 characters or fewer."
