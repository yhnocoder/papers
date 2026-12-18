from typing import Any, cast

from pylatexenc.latex2text import LatexNodes2Text, MacroTextSpec, get_default_latex_context_db  # pyright: ignore[reportMissingTypeStubs]


def as_written(node: Any, *_rest: Any, **_named: Any) -> str:  # noqa: ANN401
    return node.latex_verbatim()


def converter() -> Any:  # noqa: ANN401
    context = cast("Any", get_default_latex_context_db()).filter_context()
    context.set_unknown_macro_spec(MacroTextSpec("", simplify_repl=as_written))
    return LatexNodes2Text(latex_context=context, math_mode="verbatim", strict_latex_spaces=True, keep_comments=True)


CONVERTER = converter()


def unicode_of(tex: str) -> str:
    text: str = CONVERTER.latex_to_text(tex)
    return " ".join(text.split())
