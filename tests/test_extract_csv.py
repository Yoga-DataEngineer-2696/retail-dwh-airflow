from datetime import date

import pandas as pd
import pytest

from etl.extract_csv import EXPECTED_COLUMNS, extract_csv
from helpers import row


def write_incoming(folder, rows, name="sales_2016-09-05.csv", columns=EXPECTED_COLUMNS):
    pd.DataFrame(rows, columns=columns).to_csv(folder / name, index=False, encoding="cp1252")


@pytest.fixture
def dirs(tmp_path):
    incoming, staging = tmp_path / "incoming", tmp_path / "staging"
    incoming.mkdir()
    return incoming, staging


def test_a_normal_day_is_copied_to_staging_as_utf8(dirs):
    incoming, staging = dirs
    write_incoming(incoming, [row(1, **{"Customer Name": "José Muñoz"}), row(2)])
    result = extract_csv("2016-09-05", incoming, staging)
    assert (result.status, result.rows) == ("SUCCESS", 2)
    assert "José Muñoz" in result.path.read_text(encoding="utf-8")      # cp1252 in, UTF-8 out


def test_accepts_a_date_object_as_well_as_a_string(dirs):
    incoming, staging = dirs
    write_incoming(incoming, [row(1)])
    assert extract_csv(date(2016, 9, 5), incoming, staging).status == "SUCCESS"


def test_a_day_without_a_file_is_skipped_not_failed(dirs):
    incoming, staging = dirs
    result = extract_csv("2016-09-06", incoming, staging)
    assert (result.status, result.rows, result.path) == ("SKIPPED", 0, None)


def test_a_header_only_file_is_skipped(dirs):
    incoming, staging = dirs
    write_incoming(incoming, [])
    assert extract_csv("2016-09-05", incoming, staging).status == "SKIPPED"


def test_a_row_from_another_day_is_an_error(dirs):
    incoming, staging = dirs
    write_incoming(incoming, [row(1), row(2, **{"Order Date": "9/6/2016"})])
    with pytest.raises(ValueError, match="other than"):
        extract_csv("2016-09-05", incoming, staging)


def test_a_missing_column_is_an_error(dirs):
    incoming, staging = dirs
    columns = [c for c in EXPECTED_COLUMNS if c != "Profit"]
    write_incoming(incoming, [{k: v for k, v in row(1).items() if k != "Profit"}], columns=columns)
    with pytest.raises(ValueError, match="Profit"):
        extract_csv("2016-09-05", incoming, staging)


def test_running_a_day_twice_gives_the_same_result(dirs):
    incoming, staging = dirs
    write_incoming(incoming, [row(1), row(2)])
    first = extract_csv("2016-09-05", incoming, staging)
    second = extract_csv("2016-09-05", incoming, staging)
    assert first.rows == second.rows == 2 and len(list(staging.iterdir())) == 1
