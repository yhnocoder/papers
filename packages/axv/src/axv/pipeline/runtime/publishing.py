import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from axv.common.buckets import Remote
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.files import replace_with
from axv.common.progress import count_bar, running_total
from axv.common.storage import ONLY_IF_ABSENT, StorageError, etag_of, only_if
from axv.common.uploads import DELETE, NEW, REPLACE, Action, Context, at_once, once, refreshed
from axv.papers.config import cache_folder
from axv.pipeline.runtime.config import Settings
from axv.pipeline.runtime.results import BASE, CODE, PUBLISHED, RECORDS, Published, Results, digest, record_key, remote_prefix
from axv.pipeline.runtime.runs import RUN, Run, read_json, section
from axv.pipeline.runtime.step import Step
from axv.pipeline.runtime.summary import SUMMARY

PUBLISH_HELP = (
    "once the run is complete, upload its result of the day to the buckets named in [pipeline.remote] of the config, in place of the result"
    " there; only committed code publishes, and only over the result this run started from. Without it the run stays on this machine"
)
FETCH_AGAIN = "run this step again with --publish, which starts from the result in the bucket"


class PublishError(AxvError):
    pass


def pulled_into_cache(remote: Remote | None, path: Path, environment: Environment) -> None:
    if remote is None or path.is_file() or path.parent != environment.cache:
        return
    content = remote.pool.get(path.name)
    if content is not None:
        replace_with(path, content)
        environment.stderr.write(f"Pulled {path.name} from {remote.buckets.pool} to {path}\n")


def publishable(settings: Settings, environment: Environment) -> Remote:
    if settings.remote is None:
        raise PublishError("--publish needs the buckets, named in [pipeline.remote] of the config")
    code = environment.code()
    if code is None:
        raise PublishError("--publish needs to know the code that runs, and this axv is not in a git checkout")
    if code.get("dirty"):
        raise PublishError("--publish runs only committed code, and the git checkout of this axv has changes that are not committed")
    return settings.remote


@dataclass(slots=True)
class Plan:
    waves: list[list[Action]] = field(default_factory=list[list[Action]])
    unchanged: list[str] = field(default_factory=list[str])
    kept: list[tuple[Path, Published]] = field(default_factory=list[tuple[Path, Published]])

    @property
    def actions(self) -> list[Action]:
        return [action for wave in self.waves for action in wave]

    def shown(self) -> dict[str, Any]:
        return {
            "writes": [action.shown() for action in self.actions],
            "new": sum(action.kind == NEW for action in self.actions),
            "replaced": sum(action.kind == REPLACE for action in self.actions),
            "deleted": sum(action.kind == DELETE for action in self.actions),
            "unchanged": self.unchanged,
        }


def refusal_of_code(result: Path, published: Published) -> str | None:
    code = section(read_json(result / RUN), CODE)
    name = Run.of(result).full_name
    if code.get("dirty"):
        return f"{name} ran with changes to the code that were not committed (on top of {str(code.get('commit'))[:12]})"
    if not published.complete:
        return f"{name} holds no whole result of {published.step.title} for {published.date}"
    return None


@dataclass(frozen=True, slots=True)
class Held:
    content: bytes | None

    @property
    def digest(self) -> str | None:
        return None if self.content is None else digest(self.content)

    @property
    def summary(self) -> Mapping[str, Any] | None:
        return None if self.content is None else json.loads(self.content)


def planned(results: Results, chosen: Sequence[tuple[Path, Step]], remote: Remote, context: Context, *, allow_unrecorded: bool) -> Plan:
    order = list(results.steps)
    with count_bar(context.stderr, f"Reading the results of {len(chosen)} runs on this machine") as report:
        found = at_once(lambda item: (item[0], item[1], results.published(*item)), chosen, report)
    items = sorted(found, key=lambda item: order.index(item[1].name))
    dates = {published.date for _result, _step, published in items}
    if len(dates) != 1:
        raise PublishError(f"publish the results of one day at a time, not of {', '.join(sorted(dates))}")
    pool = remote.pool
    date = next(iter(dates))
    with count_bar(context.stderr, f"Reading the summaries of {date} in {pool.name}") as report:
        summaries = at_once(lambda step: pool.get(remote_prefix(date, step) + SUMMARY), list(results.steps.values()), report)
    held = {name: Held(content) for name, content in zip(results.steps, summaries, strict=True)}
    changed = [(result, step, published) for result, step, published in items if held[step.name].digest != published.digest]
    reasons = [reason for result, _step, published in changed if (reason := refusal_of_code(result, published))]
    unrecorded = [Run.of(result).full_name for result, _step, _published in changed if not section(read_json(result / RUN), CODE)]
    if unrecorded and not allow_unrecorded:
        reasons.append(f"{', '.join(unrecorded)} do not record the code they ran with; to publish them all the same, add --allow-unrecorded")
    if reasons:
        raise PublishError("nothing is published: " + "; ".join(reasons))
    pushed = {step.name: published for _result, step, published in items}
    if problems := problems_of(results, pushed, held, pool.name):
        raise PublishError("nothing is published: " + "; ".join(dict.fromkeys(problems)))
    plan = Plan(kept=[(result, published) for result, _step, published in items])
    plan.unchanged = [
        f"{remote_prefix(published.date, step)} {published.run}" for _result, step, published in items if held[step.name].digest == published.digest
    ]
    before: list[Action] = []
    after: list[list[Action]] = []
    for result, step, _published in changed:
        if step.uploads is not None:
            extra = step.uploads(result, remote, context)
            before += extra.before
            after += [list(wave) for wave in extra.after]
    with count_bar(context.stderr, f"Comparing {len(changed)} results with {pool.name}") as report:
        waves = at_once(lambda item: result_waves(item[2], held[item[1].name], remote), changed, report)
    plan.waves = [wave for wave in [before, *(wave for each in waves for wave in each), *after] if wave]
    return plan


def problems_of(results: Results, pushed: Mapping[str, Published], held: Mapping[str, Held], bucket: str) -> list[str]:
    state = {name: (pushed[name].digest if name in pushed else each.digest) for name, each in held.items()}
    problems = [
        f"{published.step.title} of {published.date} in {bucket} is no longer the result {published.run} started from; {FETCH_AGAIN}"
        for name, published in pushed.items()
        if held[name].digest not in (published.digest, published.summary[BASE])
    ]
    for name in results.steps:
        summary = pushed[name].summary if name in pushed else held[name].summary
        if summary is None:
            continue
        title = results.steps[name].title
        problems += [
            f"{title} ({summary['run']}) was made from a result of {results.steps[upstream].title} that is not the one in place;"
            f" run {title} again from the latest {results.steps[upstream].title}, then publish both"
            for upstream, recorded in summary["upstream"].items()
            if state.get(upstream) != recorded["summary"]
        ]
    return problems


def result_waves(published: Published, there: Held, remote: Remote) -> list[list[Action]]:
    pool = remote.pool
    prefix = remote_prefix(published.date, published.step)
    listed = {key: tag for key, tag in pool.keys(prefix).items() if not key.startswith(prefix + RECORDS + "/")}
    files = once(pool, record_key(published.date, published.step, published.run), published.record())
    for name, content in published.files.items():
        files += refreshed(pool, prefix + name, content, listed)
    summary_key = prefix + SUMMARY
    condition = ONLY_IF_ABSENT if there.content is None else only_if(etag_of(there.content))
    summary = Action(pool, summary_key, NEW if there.content is None else REPLACE, published.summary_bytes, condition)
    stale = [Action(pool, key, DELETE) for key in listed if key != summary_key and key.removeprefix(prefix) not in published.files]
    return [files, [summary], stale]


def attempted(action: Action) -> StorageError | None:
    try:
        action.done()
    except StorageError as error:
        return error
    return None


def carried_out(plan: Plan, stderr: TextIO) -> None:
    total, done = len(plan.actions), 0
    with count_bar(stderr, f"Writing {total} objects to the buckets") as report:
        advance = running_total(report, total)
        for wave in plan.waves:
            failures = at_once(attempted, wave, lambda _finished, _count: advance(1))
            done += sum(failure is None for failure in failures)
            if errors := [failure for failure in failures if failure is not None]:
                raise PublishError(
                    f"{errors[0]}; {done} of {total} writes were done, readers still find the results whose {SUMMARY} was not written as they were,"
                    " and publishing again does the rest"
                )
    for result, published in plan.kept:
        part = result / published.step.name
        if not (part / PUBLISHED).is_file():
            (part / PUBLISHED).write_bytes(published.summary_bytes)
    stderr.write(f"Published {total} writes to the buckets\n")


def published_at_end(request: Any, run: Run, steps: Sequence[Step]) -> None:  # noqa: ANN401
    settings, environment = request.settings, request.environment
    if not read_json(run.result / SUMMARY).get("complete"):
        environment.stderr.write(f"Not published: run {run.full_name} is not complete\n")
        return
    remote = publishable(settings, environment)
    results = Results(request.flow.steps, settings.folder, remote, environment.stderr)
    context = Context(cache_folder(None, request.options.config, environment), environment.cache, environment.stderr)
    plan = planned(results, [(run.result, step) for step in steps], remote, context, allow_unrecorded=False)
    carried_out(plan, environment.stderr)
