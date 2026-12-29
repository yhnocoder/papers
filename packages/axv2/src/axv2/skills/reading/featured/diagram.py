import sys
from pathlib import Path

import resvg_py

source = Path(sys.argv[1])
target = source.parent / "figures" / "diagrams" / source.with_suffix(".png").name
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(resvg_py.svg_to_bytes(svg_string=source.read_text(), width=1800, background="#ffffff"))
print(target)
