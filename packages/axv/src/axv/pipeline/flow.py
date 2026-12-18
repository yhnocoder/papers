from axv.pipeline.compose import step as compose
from axv.pipeline.curate import step as curate
from axv.pipeline.reading import step as reading
from axv.pipeline.recall import abstract, main_text
from axv.pipeline.runtime.step import Flow
from axv.pipeline.translate import step as translate

FLOW = Flow(
    {
        "recall run": (abstract.STEP, main_text.STEP),
        "recall abstract": (abstract.STEP,),
        "recall main-text": (main_text.STEP,),
        "curate": (curate.STEP,),
        "reading": (reading.STEP,),
        "translate": (translate.STEP,),
        "compose": (compose.STEP,),
    }
)
