import json

import pandas as pd
import pytest

from etl.validate import ValidationError, validate
from helpers import RUN_DATE, TODAY, edit_csv


def folder(staged_day):
    return staged_day / "transformed_2016-09-05"


def check(staged_day):
    return validate(RUN_DATE, staged_day, today=TODAY)


def break_fact(staged_day, change):
    edit_csv(folder(staged_day) / "fact_sales.csv", change)


def set_cells(**cells):
    """Return a change function: set_cells(customer_id=(0, None)) sets row 0's customer_id to empty."""
    def change(df):
        for column, (index, value) in cells.items():
            df.loc[index, column] = value
    return change


def test_clean_day_passes_all_five_checks(staged_day):
    results = check(staged_day)
    assert len(results) == 5 and all(r.passed for r in results)


def test_null_key_is_caught(staged_day):
    break_fact(staged_day, set_cells(customer_id=(0, None)))
    with pytest.raises(ValidationError, match=r"fact_sales.customer_id: 1 empty"):
        check(staged_day)


def test_product_missing_from_the_dimension_is_caught(staged_day):
    break_fact(staged_day, set_cells(product_id=(1, "NOPE-999")))
    with pytest.raises(ValidationError, match="product not in dim_product"):
        check(staged_day)


def test_customer_and_region_orphans_are_caught(staged_day):
    break_fact(staged_day, set_cells(customer_id=(0, "ZZ-000"), city=(1, "Atlantis")))
    with pytest.raises(ValidationError) as exc:
        check(staged_day)
    assert "customer not in dim_customer" in str(exc.value) and "region not in dim_region" in str(exc.value)


def test_several_problems_are_reported_together(staged_day):
    break_fact(staged_day, set_cells(customer_id=(0, None), product_id=(1, "NOPE-999"), quantity=(2, "0")))
    with pytest.raises(ValidationError) as exc:
        check(staged_day)
    message = str(exc.value)
    assert "1 nulls" in message and "3 referential" in message and "4 value checks" in message


def test_duplicate_row_id_is_caught(staged_day):
    break_fact(staged_day, set_cells(row_id=(1, "1")))
    with pytest.raises(ValidationError, match="share a business key"):
        check(staged_day)


def test_duplicate_business_key_in_a_dimension_is_caught(staged_day):
    edit_csv(folder(staged_day) / "dim_customer.csv", lambda df: pd.concat([df, df.iloc[[0]]]))
    with pytest.raises(ValidationError, match="dim_customer"):
        check(staged_day)


@pytest.mark.parametrize("column,value,message", [
    ("quantity", "0", "quantity must be > 0"),
    ("quantity", "abc", "non-numeric"),
    ("sales_amount", "-1", "sales_amount must be >= 0"),
    ("discount", "1.5", "discount must be between 0 and 1"),
    ("date_key", "20160906", "other than 20160905"),
])
def test_bad_values_are_caught(staged_day, column, value, message):
    break_fact(staged_day, set_cells(**{column: (0, value)}))
    with pytest.raises(ValidationError, match=message):
        check(staged_day)


def test_negative_profit_is_allowed(staged_day):
    assert (pd.read_csv(folder(staged_day) / "fact_sales.csv")["profit"] < 0).any()
    check(staged_day)                                   # row 3 has profit -5 and the day still passes


def test_a_lost_fact_row_fails_the_row_count_reconciliation(staged_day):
    break_fact(staged_day, lambda df: df.drop(index=0))
    with pytest.raises(ValidationError, match="5 row-count reconciliation"):
        check(staged_day)


def test_manifest_that_disagrees_with_the_extract_is_caught(staged_day):
    path = folder(staged_day) / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["rows_in"] = 99
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValidationError, match="extracted file has 4"):
        check(staged_day)


def test_a_run_date_in_the_future_is_caught(staged_day):
    with pytest.raises(ValidationError, match="outside"):
        validate(RUN_DATE, staged_day, today=RUN_DATE.replace(year=2010))
