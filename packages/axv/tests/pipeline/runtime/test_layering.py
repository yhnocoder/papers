import subprocess
import sys

IMPORT_RUNTIME = """
import importlib, pkgutil, sys
import axv.pipeline.runtime as runtime
for each in pkgutil.walk_packages(runtime.__path__, runtime.__name__ + "."):
    importlib.import_module(each.name)
print(" ".join(sorted(name for name in sys.modules if name.startswith(("axv.pipeline.flow", "axv.pipeline.recall", "axv.pipeline.curate")))))
"""


def test_the_runtime_imports_no_stage_and_not_the_flow_that_joins_them():
    loaded = subprocess.run([sys.executable, "-c", IMPORT_RUNTIME], capture_output=True, text=True, check=True).stdout.split()  # noqa: S603
    assert loaded == []
