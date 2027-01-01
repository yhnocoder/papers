from datetime import date, datetime
from pathlib import Path

from ..config import library_dir
from ..day import Day, DayRevision
from ..glossary.store import connection
from .magazine import documents
from .publish import edition_revision, read_snapshot


def history(day: date, local: Path | str | None) -> list[DayRevision]:
    root = library_dir() if local is None else Path(local).expanduser()
    with connection(root / "library.sqlite") as db:
        rows = db.execute(
            """SELECT v.revision,v.generated_at,v.published_at FROM day_versions v
            JOIN publications p ON v.day=p.day
            WHERE v.day=? ORDER BY v.revision=p.day_revision DESC, v.published_at DESC, v.rowid DESC""",
            (day.isoformat(),),
        )
        return [
            DayRevision(
                row["revision"],
                datetime.fromisoformat(row["generated_at"]),
                datetime.fromisoformat(row["published_at"]),
            )
            for row in rows
        ]


def load_day(day: date, revision: str | None, local: Path | str | None) -> Day:
    root = (library_dir() if local is None else Path(local).expanduser()).resolve()
    with connection(root / "library.sqlite") as db:
        row = db.execute(
            """SELECT v.generated_at,v.revision FROM publications p
            JOIN day_versions v ON v.day=p.day AND v.revision=p.day_revision WHERE p.day=?""",
            (day.isoformat(),),
        ).fetchone()
    if not row:
        raise FileNotFoundError(f"No published Day for {day}")
    if revision is None or revision == row["revision"]:
        revision = str(row["revision"])
        created = datetime.fromisoformat(row["generated_at"])
    else:
        matches = [v for v in history(day, root) if v.revision.startswith(revision)] if revision else []
        if not matches:
            raise KeyError(f"Unknown revision for {day}: {revision}")
        if len(matches) > 1:
            raise ValueError(f"Ambiguous revision for {day}: {revision}")
        revision, created = matches[0].revision, matches[0].created
    result = read_snapshot(root, revision, created)
    if result is None:
        result = Day.load(Day.archive_path(root, day, created))
    if result.date != day or result.created != created or edition_revision(result, documents(result)[0]) != revision:
        raise ValueError(f"Saved Day for {day} does not match published revision {revision}")
    result.base_revision = revision
    result.base_library = root
    return result
