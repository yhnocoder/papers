import re
from pathlib import Path

from axv.common.buckets import Remote
from axv.common.storage import ONLY_IF_ABSENT, etag_of, only_if
from axv.common.uploads import NEW, REPLACE, Action, Context, Uploads, gone, refreshed
from axv.pipeline.compose import STAGE
from axv.pipeline.compose.assembly import EDITION, EDITION_FILE
from axv.pipeline.reading.step import GLOSSARY, GLOSSARY_FILE
from axv.pipeline.runtime.publishing import FETCH_AGAIN, PublishError
from axv.pipeline.runtime.results import digest
from axv.pipeline.runtime.runs import RUN, located, read_json

EDITIONS = "editions"
UPSTREAMS = ("reading", "translate")
MADE_BY_COMPOSE = re.compile(r"^(edition\.json|\d{4}\.\d{4,5}-[^/]+\.png)$")


def edition_actions(result: Path, remote: Remote) -> list[list[Action]]:
    folder = result / EDITION
    if not (folder / EDITION_FILE).is_file():
        return []
    pool = remote.pool
    prefix = f"{EDITIONS}/{read_json(result / RUN)['date']}/"
    listed = pool.keys(prefix)
    files = {path.name: path.read_bytes() for path in sorted(folder.iterdir()) if path.is_file() and MADE_BY_COMPOSE.match(path.name)}
    pictures = [action for name, content in files.items() if name != EDITION_FILE for action in refreshed(pool, prefix + name, content, listed)]
    edition = refreshed(pool, prefix + EDITION_FILE, files[EDITION_FILE], listed)
    stale = [key for key in listed if MADE_BY_COMPOSE.match(key.removeprefix(prefix)) and key.removeprefix(prefix) not in files]
    return [pictures, edition, gone(pool, stale)]


def glossary_actions(result: Path, remote: Remote, context: Context) -> list[Action]:
    chosen = read_json(result / RUN)[STAGE]
    merged = result / STAGE / GLOSSARY_FILE
    if not merged.is_file() or located(chosen[GLOSSARY], result.parents[3]) != context.cache / GLOSSARY_FILE:
        return []
    pool = remote.pool
    content, there = merged.read_bytes(), pool.get(GLOSSARY_FILE)
    if there is None:
        return [Action(pool, GLOSSARY_FILE, NEW, content, ONLY_IF_ABSENT)]
    if digest(there) == digest(content):
        return []
    if digest(there) != chosen.get(f"{GLOSSARY}_sha256"):
        raise PublishError(f"{GLOSSARY_FILE} in {pool.name} changed after this compose run read it, so its merge would undo that change; {FETCH_AGAIN}")
    return [Action(pool, GLOSSARY_FILE, REPLACE, content, only_if(etag_of(there)))]


def uploads(result: Path, remote: Remote, context: Context) -> Uploads:
    return Uploads(after=[*edition_actions(result, remote), glossary_actions(result, remote, context)])


def sources_before_runs_named_them(result: Path) -> dict[str, str | None]:
    edition = result / EDITION / EDITION_FILE
    if not edition.is_file():
        return {}
    named = read_json(edition)["sources"]
    label = result.parent.name
    found: dict[str, str | None] = {}
    for stage in UPSTREAMS:
        runs: list[str] = named.get(stage) or []
        if len(runs) > 1:
            raise PublishError(f"the edition of {result.name} was put together from {len(runs)} runs of {stage}; compose the day again to publish it")
        found[stage] = f"{stage}/{label}/{runs[0]}" if runs else None
    return found
