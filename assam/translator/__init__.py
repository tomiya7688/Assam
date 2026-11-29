"""ターゲット変換の土台(WP-C1/C2): 対応表v2のloader・記号的expander・資源割当て・網羅検査。

ターゲット固有のencoder・linker・ABIは含まない(設計: ターゲット変換 §1)。
"""

from .coverage import TranslationCoverage
from .expanded import ExpandedInstruction
from .lifter import TargetLifter
from .expander import MappingExpander
from .mapping_loader import TargetMapping, TargetMappingLoader
from .resources import ResourceMap
from .translation_error import TranslationError
from .unliftable_error import UnliftableTargetInstruction
from .unsupported_error import UnsupportedCoreInstruction

__all__ = [
    "ExpandedInstruction",
    "MappingExpander",
    "ResourceMap",
    "TargetMapping",
    "TargetMappingLoader",
    "TranslationCoverage",
    "TargetLifter",
    "TranslationError",
    "UnliftableTargetInstruction",
    "UnsupportedCoreInstruction",
]
