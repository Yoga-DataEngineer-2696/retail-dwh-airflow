import json

import pandas as pd
import pytest

from etl.transform import build_dim_date, build_dimensions, build_fact, clean_sales, transform
from helpers import HOLIDAYS_2016, RUN_DATE, row, sample_rows, write_extracted


def raw_frame(rows):
    return pd.DataFrame(rows, dtype=str)


def test_text_is_trimmed_and_types_are_set():
    clean, _ = clean_sales(raw_frame([row(1, **{"Product Name": "  Chair A  "})]))
    assert clean.loc[0, "product_name"] == "Chair A"
    assert clean.loc[0, "quantity"] == 2 and clean.loc[0, "discount"] == 0.2
    assert clean.loc[0, "order_date"] == pd.Timestamp("2016-09-05")


def test_unit_price_is_sales_divided_by_quantity_times_one_minus_discount():
    clean, _ = clean_sales(raw_frame([row(1)]))        # 100 / (2 * 0.8)
    assert clean.loc[0, "unit_price"] == 62.5


def test_discount_of_100_percent_gives_null_price_not_infinity():
    clean, _ = clean_sales(raw_frame([row(1, Discount="1")]))
    assert pd.isna(clean.loc[0, "unit_price"])


def test_empty_text_becomes_null():
    clean, _ = clean_sales(raw_frame([row(1, **{"Customer ID": ""})]))
    assert pd.isna(clean.loc[0, "customer_id"])


def test_duplicate_line_differing_only_by_row_id_is_dropped():
    clean, dropped = clean_sales(raw_frame(sample_rows()))
    assert dropped == [4]
    assert clean["row_id"].tolist() == [1, 2, 3]       # the first of the pair is kept


def test_same_product_on_two_lines_with_different_quantity_is_not_a_duplicate():
    rows = [row(1), row(2, Quantity="5")]
    clean, dropped = clean_sales(raw_frame(rows))
    assert dropped == [] and len(clean) == 2


def test_garbage_in_a_number_column_stops_the_run():
    with pytest.raises(ValueError):
        clean_sales(raw_frame([row(1, Sales="abc")]))


def test_postal_code_ship_date_and_ship_mode_are_not_carried():
    clean, _ = clean_sales(raw_frame([row(1)]))
    assert not {"postal_code", "ship_date", "ship_mode", "Postal Code"} & set(clean.columns)


def test_dim_date_has_every_day_of_the_year():
    assert len(build_dim_date(2016, [])) == 366          # leap year
    assert len(build_dim_date(2015, [])) == 365


def test_dim_date_flags_only_nationwide_holidays():
    d = build_dim_date(2016, HOLIDAYS_2016).set_index("full_date")
    assert d.loc["2016-09-05", "is_holiday"] == 1 and d.loc["2016-09-05", "holiday_name"] == "Labour Day"
    assert d.loc["2016-10-31", "is_holiday"] == 0        # state-only holiday
    assert d["is_holiday"].sum() == 1
    assert d.loc["2016-09-05", "weekday"] == "Monday" and d.loc["2016-09-05", "quarter"] == 3


def test_dimensions_are_distinct_business_keys():
    clean, _ = clean_sales(raw_frame(sample_rows()))
    dims = build_dimensions(clean)
    assert len(dims["dim_product"]) == 2 and len(dims["dim_customer"]) == 2 and len(dims["dim_region"]) == 2


def test_fact_has_date_key_and_one_row_per_clean_line():
    clean, _ = clean_sales(raw_frame(sample_rows()))
    fact = build_fact(clean)
    assert fact["row_id"].tolist() == [1, 2, 3]
    assert set(fact["date_key"]) == {20160905}
    assert fact.loc[0, "sales_amount"] == 100


def test_transform_writes_all_files_and_a_manifest(tmp_path):
    write_extracted(tmp_path, sample_rows())
    result, _ = transform(RUN_DATE, tmp_path, holidays=HOLIDAYS_2016)
    folder = tmp_path / "transformed_2016-09-05"
    names = {p.name for p in folder.iterdir()}
    assert names == {"dim_date.csv", "dim_product.csv", "dim_customer.csv", "dim_region.csv",
                     "fact_sales.csv", "clean_sales.csv", "manifest.json"}
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["rows_in"] == 4 and manifest["rows_out"] == 3
    assert manifest["duplicates_dropped"] == 1 and manifest["dropped_row_ids"] == [4]
    assert result.table_rows["fact_sales"] == 3


def test_transform_without_an_extracted_file_says_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match="extract_csv"):
        transform(RUN_DATE, tmp_path, holidays=[])
