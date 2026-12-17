from collections.abc import Sequence
from pathlib import Path
from typing import Any

from axv.catalog.config import local_directory
from axv.catalog.query import open_catalog
from axv.catalog.store import Store
from axv.common.environment import Environment
from axv.common.errors import AxvError

COLUMNS: tuple[str, ...] = ("id", "title", "authors", "cats", "comments", "abstract", "version")
SELECTED = f"select {', '.join(COLUMNS)} from catalog"  # noqa: S608
NAMED = f"""
{SELECTED}
where id in (select unnest(?))
qualify row_number() over (partition by id order by version desc, oai_datestamp desc) = 1
"""


class CatalogError(AxvError):
    pass


def catalog_files(config: Path | None, environment: Environment) -> tuple[Path, list[Path]]:
    catalog = local_directory(None, config, environment)
    files = Store(catalog).data_files()
    if not files:
        raise CatalogError(f"{catalog} holds no catalog; bring it here with axv catalog pull")
    return catalog, list(files)


def named_papers(files: Sequence[Path], ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    rows = open_catalog(files).execute(NAMED, [list(ids)]).fetchall()
    return {paper["id"]: paper for paper in (dict(zip(COLUMNS, row, strict=True)) for row in rows)}


def catalog_papers(ids: Sequence[str], config: Path | None, environment: Environment) -> dict[str, dict[str, Any]]:
    catalog, files = catalog_files(config, environment)
    found = named_papers(files, ids)
    if missing := [paper for paper in ids if paper not in found]:
        raise CatalogError(
            f"the catalog in {catalog} does not hold {', '.join(missing)}; it holds the papers of its categories since its start,"
            " as of its last axv catalog pull"
        )
    return found
