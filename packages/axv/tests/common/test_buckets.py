import subprocess

import pytest
from support.running import environment

from axv.common.buckets import Buckets, remote_for
from axv.common.code import code_of
from axv.common.storage import StorageError

WRITTEN_BY_THE_USER = """\
export AXV_S3_ENDPOINT=https://account.r2.cloudflarestorage.com
export AXV_POOL_S3_ACCESS_KEY_ID="pool-from-file"
export AXV_POOL_S3_SECRET_ACCESS_KEY='pool-secret-from-file'

# the translations
export AXV_ZH_S3_ACCESS_KEY_ID=zh-from-file
export AXV_ZH_S3_SECRET_ACCESS_KEY=zh-secret-from-file
"""


def test_the_credentials_come_from_the_file_of_exports_and_the_environment_wins_over_it(tmp_path):
    held = tmp_path / "r2-write.env"
    held.write_text(WRITTEN_BY_THE_USER)
    remote = remote_for(Buckets("pool", "zh", held), environment(tmp_path, tmp_path / "home", variables={"AXV_ZH_S3_ACCESS_KEY_ID": "zh-from-environment"}))
    assert remote is not None
    assert remote.ready
    pool, zh = remote.pool.storage, remote.translations.storage
    assert (pool.endpoint, pool.credentials.key_id, pool.credentials.secret) == (
        "https://account.r2.cloudflarestorage.com",
        "pool-from-file",
        "pool-secret-from-file",
    )
    assert (zh.credentials.key_id, zh.credentials.secret) == ("zh-from-environment", "zh-secret-from-file")


def test_without_the_file_or_the_environment_the_buckets_are_named_only_when_they_are_used(tmp_path):
    remote = remote_for(Buckets("pool", "zh", tmp_path / "r2-write.env"), environment(tmp_path, tmp_path / "home"))
    assert remote is not None
    assert not remote.ready
    with pytest.raises(
        StorageError, match=r"AXV_S3_ENDPOINT, AXV_POOL_S3_ACCESS_KEY_ID, AXV_POOL_S3_SECRET_ACCESS_KEY, in the environment or in .*r2-write\.env"
    ):
        _ = remote.pool


def git(folder, *arguments):
    return subprocess.run(["git", "-C", str(folder), *arguments], check=True, capture_output=True, text=True).stdout  # noqa: S603, S607


def test_the_code_is_the_commit_and_whether_the_folder_holds_changes_not_committed_and_changes_elsewhere_do_not_count(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    assert code_of(package) is None
    git(tmp_path, "init", "-q")
    (package / "a.py").write_text("x = 1\n")
    git(tmp_path, "add", "package/a.py")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "first")
    commit = git(tmp_path, "rev-parse", "HEAD").strip()
    assert code_of(package) == {"commit": commit, "dirty": False}
    (tmp_path / "notes.md").write_text("elsewhere\n")
    assert code_of(package) == {"commit": commit, "dirty": False}
    (package / "a.py").write_text("x = 2\n")
    assert code_of(package) == {"commit": commit, "dirty": True}
    git(tmp_path, "checkout", "-q", "package/a.py")
    (package / "new.py").write_text("")
    assert code_of(package) == {"commit": commit, "dirty": True}
