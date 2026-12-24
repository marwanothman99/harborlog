import pytest

from harborlog.errors import ValidationError
from harborlog.validate import (
    escape_like,
    parse_date,
    require_choice,
    require_code,
    require_email,
    require_int_range,
    require_interval,
    require_non_negative,
    require_positive,
    require_text,
    require_whole_number,
)


def test_require_text_strips_and_rejects_blank() -> None:
    assert require_text("  Ada  ", "name") == "Ada"
    with pytest.raises(ValidationError) as exc:
        require_text("   ", "name")
    assert exc.value.code == "blank_field"
    assert exc.value.exit_status == 2


def test_require_text_length_cap() -> None:
    with pytest.raises(ValidationError) as exc:
        require_text("x" * 201, "name")
    assert exc.value.code == "field_too_long"


def test_email_normalised_and_validated() -> None:
    assert require_email("Ada@Example.COM") == "ada@example.com"
    for bad in ["ada", "ada@", "@example.com", "a b@example.com"]:
        with pytest.raises(ValidationError):
            require_email(bad)


def test_code_charset() -> None:
    assert require_code("A-1_b", "code") == "A-1_b"
    with pytest.raises(ValidationError):
        require_code("A 1", "code")


def test_positive_and_non_negative_reject_bool() -> None:
    assert require_positive(3, "n") == 3
    assert require_non_negative(0, "n") == 0
    with pytest.raises(ValidationError):
        require_positive(0, "n")
    with pytest.raises(ValidationError):
        require_positive(True, "n")
    with pytest.raises(ValidationError):
        require_non_negative(-1, "n")


def test_choice_lists_allowed_values() -> None:
    assert require_choice("open", "status", ("open", "done")) == "open"
    with pytest.raises(ValidationError) as exc:
        require_choice("nope", "status", ("open", "done"))
    assert "open, done" in exc.value.message


def test_parse_date_strict_iso() -> None:
    assert parse_date("2027-02-28", "start").isoformat() == "2027-02-28"
    for bad in ["2027-2-8", "28/02/2027", "2027-02-30", ""]:
        with pytest.raises(ValidationError) as exc:
            parse_date(bad, "start")
        assert exc.value.code == "invalid_date"


def test_interval_must_be_forward() -> None:
    from datetime import date

    require_interval(date(2027, 1, 1), date(2027, 1, 2))
    with pytest.raises(ValidationError):
        require_interval(date(2027, 1, 2), date(2027, 1, 2))


def test_escape_like() -> None:
    assert escape_like("50%_\\") == "50\\%\\_\\\\"


def test_whole_number_and_int_range_refuse_whole() -> None:
    assert require_whole_number(3, "bad", "not whole") == 3
    for bad in (True, 1.5, "3"):
        with pytest.raises(ValidationError) as exc:
            require_whole_number(bad, "bad", "not whole")  # type: ignore[arg-type]
        assert exc.value.code == "bad"
        assert exc.value.message == "not whole"
    assert require_int_range(10, 10, 20, "range", "not whole", "outside") == 10
    assert require_int_range(20, 10, 20, "range", "not whole", "outside") == 20
    with pytest.raises(ValidationError) as exc:
        require_int_range(21, 10, 20, "range", "not whole", "outside")
    assert exc.value.message == "outside"
    with pytest.raises(ValidationError) as exc:
        require_int_range(True, 10, 20, "range", "not whole", "outside")
    assert exc.value.message == "not whole"
