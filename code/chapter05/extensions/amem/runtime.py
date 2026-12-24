"""Load pinned original code with explicitly recorded local adaptations."""
import importlib.util
import os
import re

from prepare_assets import HERE, prepare


def load_original(*, repair_missing_re=False):
    prepare()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    spec = importlib.util.spec_from_file_location("amem_original", HERE / "upstream/A-mem/memory_layer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if repair_missing_re:
        # Upstream calls re.sub without importing re. Do not rewrite the source.
        module.re = re
    return module
