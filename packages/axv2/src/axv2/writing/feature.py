from pathlib import Path

from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE

from ..feature_progress import report
from ..featured import write_featured
from ..papers import Paper
from ..translation import translate
from ..usage import measured


@task(name="Write", cache_policy=NO_CACHE, retries=0)
def write_task(paper: Paper, force: bool) -> Path:
    report("preparing")
    path = write_featured(paper, force)
    report("written")
    return path


@task(name="Translate", cache_policy=NO_CACHE, retries=0)
def translate_task(paper: Paper) -> Path:
    report("translating")
    try:
        path = translate(paper)
    except Exception:
        report("translation_failed")
        raise
    report("translated")
    return path


@flow(persist_result=False, retries=0)
@measured
def feature_flow(paper: Paper, *, force: bool = False) -> Path:
    translation = translate_task.submit(paper)
    writing = write_task.submit(paper, force)
    translation.wait()
    if translation.state.is_failed():
        get_run_logger().warning("%s 翻译失败，保留深读稿。下次运行会补译。", paper.name)
    else:
        translation.result()
    return writing.result()
