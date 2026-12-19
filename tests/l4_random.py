"""L4の差分検査に使う乱数プログラム。本体は assam/core_random.py にある（ここは再輸出のみ）。"""

from assam.core_random import (  # noqa: F401
    ADDRESS_REGISTER,
    ALU,
    BOUNDARY,
    BRANCHES,
    LOADS,
    MEMORY_BYTES,
    STORES,
    VALUE_REGISTERS,
    boundary_value,
    random_program,
    random_programs,
)
