from etl.run_sql import split_statements


def test_comments_are_dropped_and_statements_split():
    text = "-- a comment\nCREATE TABLE a (x INT);\n\n-- another\nCREATE TABLE b (y INT);\n"
    assert split_statements(text) == ["CREATE TABLE a (x INT)", "CREATE TABLE b (y INT)"]
