import csv
import json
from collections.abc import Iterator, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, TextIO

import duckdb

from axv.common.errors import AxvError

FORMATS = ("table", "jsonl", "csv")
KINDS = ("new", "replacement", "all")
LISTING = "select * from catalog where oai_datestamp = ? and (kind = ? or ? = 'all') order by id, version"
BATCH = 2000
CATALOG_VIEW = """
create view catalog as
select stored.*, chosen.kind
from read_parquet([{files}]) as stored
join (
    select file_index, file_row_number, case when version = min(version) over (partition by id) then 'new' else 'replacement' end as kind
    from read_parquet([{files}])
    qualify row_number() over (partition by id, version order by oai_datestamp, source) = 1
) as chosen using (file_index, file_row_number)
"""


class QueryError(AxvError):
    pass


def open_catalog(files: Sequence[Path]) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute("set TimeZone = 'UTC'")
    try:
        connection.execute(CATALOG_VIEW.format(files=", ".join(quoted(str(file)) for file in files)))
    except duckdb.Error as error:
        raise QueryError(f"the data files of the catalog cannot be read: {error}") from None
    return connection


def quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def listing(day: date, kind: str) -> tuple[str, list[object]]:
    return LISTING, [day, kind, kind]


def answer(connection: duckdb.DuckDBPyConnection, query: str, layout: str, stream: TextIO, parameters: Sequence[object] = ()) -> None:
    asked = (connection, query, list(parameters))
    try:
        if layout == "table":
            stream.write(f"{connection.sql(query, params=list(parameters))}\n")
        elif layout == "jsonl":
            stream.writelines(json.dumps(dict(zip(names, row, strict=True)), ensure_ascii=False, default=plain) + "\n" for names, row in rows(*asked))
        else:
            write_csv(rows(*asked), stream)
    except duckdb.Error as error:
        raise QueryError(str(error)) from None


def write_csv(found: Iterator[tuple[list[str], tuple[Any, ...]]], stream: TextIO) -> None:
    writer = csv.writer(stream, lineterminator="\n")
    for number, (names, row) in enumerate(found):
        if number == 0:
            writer.writerow(names)
        writer.writerow(cell(value) for value in row)


def rows(connection: duckdb.DuckDBPyConnection, query: str, parameters: list[object]) -> Iterator[tuple[list[str], tuple[Any, ...]]]:
    result = connection.execute(query, parameters)
    names = [column[0] for column in result.description or []]
    while batch := result.fetchmany(BATCH):
        for row in batch:
            yield names, row


def plain(value: object) -> str:
    return value.isoformat() if isinstance(value, date | datetime) else str(value)


def cell(value: object) -> object:
    if isinstance(value, list | dict):
        return json.dumps(value, ensure_ascii=False, default=plain)
    return plain(value) if isinstance(value, date | datetime) else value
