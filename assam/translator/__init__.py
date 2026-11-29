"""ターゲット変換の土台(WP-C1): 対応表v2のloader・記号的expander・資源割当て。

ターゲット固有のencoder・linker・ABIは含まない(設計: ターゲット変換 §1)。
"""

from .expanded import ExpandedInstruction
from .expander import MappingExpander
from .mapping_loader import TargetMapping, TargetMappingLoader
from .resources import ResourceMap
from .translation_error import TranslationError
from .unsupported_error import UnsupportedCoreInstruction

__all__ = [
    "ExpandedInstruction",
    "MappingExpander",
    "ResourceMap",
    "TargetMapping",
    "TargetMappingLoader",
    "TranslationError",
    "UnsupportedCoreInstruction",
]
