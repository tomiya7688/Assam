"""ASSAM: a small, JSON-backed abstract assembly language."""

from .ir import Instruction, Program
from .parser import ParseError, parse, parse_program
from .vm import VM, VMError
from .debugger import DebugState, Debugger
from .terminal import BasicTerminal, Message, TerminalBus
from .instruction_set import InstructionSet
from .profile import ProgramProfile
from .c_frontend import CTranslator
from .analyzer import ProgramAnalyzer
from .core_diagnostic import CoreDiagnostic
from .core_syntax_error import CoreSyntaxError
from .core_parser import CoreParser
from .core_emitter import CoreEmitter

__all__ = [
    "BasicTerminal",
    "CTranslator",
    "CoreDiagnostic",
    "CoreEmitter",
    "CoreParser",
    "CoreSyntaxError",
    "DebugState",
    "Debugger",
    "Instruction",
    "InstructionSet",
    "Message",
    "ParseError",
    "Program",
    "ProgramAnalyzer",
    "ProgramProfile",
    "TerminalBus",
    "VM",
    "VMError",
    "parse",
    "parse_program",
]
