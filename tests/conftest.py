import pytest

from etl.transform import transform
from helpers import HOLIDAYS_2016, RUN_DATE, sample_rows, write_extracted


@pytest.fixture
def staged_day(tmp_path):
    """A staging folder holding one transformed day (3 clean lines out of 4; 1 duplicate dropped)."""
    write_extracted(tmp_path, sample_rows())
    transform(RUN_DATE, tmp_path, holidays=HOLIDAYS_2016)
    return tmp_path
