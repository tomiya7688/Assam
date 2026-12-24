import argparse
import json
import sys
from pathlib import Path
from .generator import read
from .parser import parse_program
from .vm import VM
from .c_frontend import CTranslator
from .analyzer import ProgramAnalyzer
from .core_parser import CoreParser
from .core_syntax_error import CoreSyntaxError
from .profile import DRAFT_REMOVED_MESSAGE


# {"責務": "core系コマンドを実行し、結果を標準出力へ書く", "処理": ["サブコマンドごとにcore_toolsを呼ぶ", "結果をJSONまたはテキストで出す", "検査・lintの指定に応じて終了コードを決める"], "引数": ["args: 解析済みの引数", "tools: core_toolsモジュール"], "戻り値": ["終了コード"], "副作用": ["標準出力へ書く", "--trace-fileならファイルを書く"], "エラー": ["構文違反は診断として呼出し側（main）が扱う。--json-diagnosticsのときは標準出力へ診断を出して2を返す"]}
def _run_core(args, tools) -> int:
    command = args.core_command
    if command == "basis":
        if args.format == "markdown":
            print(tools.basis_markdown(), end="")
            return 0
        for row in tools.basis():
            kinds = ", ".join(operand["kind"] for operand in row["operands"])
            print(f"{row['mnemonic']}\t{kinds}")
        return 0
    if command == "explain":
        if args.all:
            for code, text in tools.all_explanations():
                print(f"{code}\t{text}")
            return 0
        if args.code is None:
            print("explain: give a code or --all", file=sys.stderr)
            return 2
        text = tools.explain(args.code)
        if text is None:
            print(f"unknown code: {args.code}", file=sys.stderr)
            return 2
        print(text)
        return 0
    if command == "branch-coverage":
        from . import conformance_tools
        from . import core_coverage

        cases = conformance_tools.load_dir(args.dir)
        report = core_coverage.branch_coverage(cases)
        print(core_coverage.format_branch_coverage(report, args.format), end="")
        return 0
    if command == "compare":
        result = tools.compare_observations(
            args.before.read_bytes(), args.after.read_bytes(), max_steps=args.max_steps
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["same"] else 1
    if command == "random":
        from . import core_random

        if args.as_case:
            case = core_random.random_case(args.seed, args.as_case, length=args.length)
            print(json.dumps(case, ensure_ascii=False, indent=2))
        else:
            print(core_random.random_program(args.seed, args.length), end="")
        return 0
    if command == "seed-repro":
        from . import core_seed_repro

        # 1行に1つのseedの報告を書き、1つでも不一致があれば終了コード1を返す
        all_same = True
        for seed in range(args.seed, args.seed + args.count):
            report = core_seed_repro.seed_repro(seed, args.length)
            all_same = all_same and report["same_text"] and report["same_status"]
            print(json.dumps(report, ensure_ascii=False))
        return 0 if all_same else 1
    if command == "diff":
        difference = tools.diff(
            args.before.read_bytes(),
            args.after.read_bytes(),
            ignore_labels=args.ignore_labels,
        )
        print(difference, end="")
        return 1 if difference else 0
    if command == "ir-diff":
        from . import core_ir_diff
        from .ir import Program

        difference = core_ir_diff.ir_diff(
            Program.from_json(args.before.read_text(encoding="utf-8")),
            Program.from_json(args.after.read_text(encoding="utf-8")),
        )
        print(difference, end="")
        return 1 if difference else 0
    if command == "derived":
        rows = tools.derived_table()
        if args.format == "json":
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        for row in rows:
            print(f"{row['name']}\t{', '.join(row['operands'])}")
        return 0
    if command == "expand":
        from .core_derived_expand import expand_derived

        try:
            lines = expand_derived(args.name)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        for line in lines:
            print(line)
        return 0
    if command == "ir-stats":
        from . import core_ir_stats
        from .ir import Program

        program = Program.from_json(args.file.read_text(encoding="utf-8"))
        report = core_ir_stats.ir_stats(program)
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"instructions={report['instructions']} labels={report['labels']}")
        return 0
    if command == "density":
        from . import core_density

        rows = core_density.density_report(args.dir)
        if args.format == "text":
            for row in rows:
                per = row["bytes_per_instruction"]
                per_text = "null" if per is None else f"{per:.2f}"
                print(
                    f"{row['case']} instructions={row['instructions']} "
                    f"memory_bytes={row['memory_bytes']} bytes_per_instruction={per_text}"
                )
            return 0
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if command == "ir-check":
        from . import core_ir_check

        # JSONとして読めないファイルも、IRの不正と同じ形（invalid: 理由）で報告する。
        try:
            value = json.loads(args.file.read_text(encoding="utf-8"))
        except ValueError as exc:
            print(f"invalid: {exc}")
            return 1
        result = core_ir_check.check_ir(value)
        if not result["ok"]:
            print(f"invalid: {result['error']}")
            return 1
        print("ok")
        return 0
    source = args.file.read_bytes()
    if command == "to-ir":
        from .core_to_ir import text_to_ir

        try:
            ir = text_to_ir(source, spelling=args.spelling)
        except CoreSyntaxError as exc:
            first = exc.diagnostics[0]
            print(
                f"error: Core v1 source has {len(exc.diagnostics)} diagnostic(s); "
                f"first: line {first.line}, column {first.column}: {first.code}: {first.message}",
                file=sys.stderr,
            )
            return 1
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(ir, ensure_ascii=False, indent=2))
        return 0
    if command == "check" and args.json_diagnostics:
        try:
            result = tools.check(source)
        except CoreSyntaxError as exc:
            print(
                json.dumps(
                    [d.to_dict() for d in exc.diagnostics], ensure_ascii=False, indent=2
                )
            )
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if command == "fmt":
        if args.check:
            return 0 if tools.is_formatted(source) else 1
        print(
            tools.format_text(
                source, spelling=args.spelling, input_spelling=args.input_spelling
            ),
            end="",
        )
        return 0
    if command == "lint":
        warnings = tools.lint(source)
        if args.format == "text":
            for item in warnings:
                print(
                    f"line {item['line']}: {item['code']} {item.get('label', item.get('opcode', ''))}"
                )
        else:
            print(json.dumps(warnings, ensure_ascii=False, indent=2))
        return 1 if args.strict and warnings else 0
    if command == "watch":
        print(
            json.dumps(
                tools.watch(source, args.register, max_steps=args.max_steps),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if command == "until":
        print(
            json.dumps(
                tools.run_until_pc(source, args.pc, max_steps=args.max_steps),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if command == "shrink":
        from . import core_random

        predicate = core_random.observation_predicate(
            status=args.status, trap=args.trap, max_steps=args.max_steps
        )
        try:
            print(core_random.shrink(source.decode("utf-8"), predicate), end="")
        except ValueError as exc:
            print(f"shrink: {exc}", file=sys.stderr)
            return 1
        return 0
    if command == "assemble":
        print(tools.assemble_text(source), end="")
        return 0
    if command == "disassemble":
        from .core_disasm import disassemble

        print(disassemble(source), end="")
        return 0
    if command == "symbols":
        symbols = tools.unused_symbols(source) if args.unused else tools.symbols(source)
        print(json.dumps(symbols, ensure_ascii=False, indent=2))
        return 0
    if command == "step":
        print(
            json.dumps(
                tools.step_state(source, args.steps), ensure_ascii=False, indent=2
            )
        )
        return 0
    if command == "run":
        segments = []
        for item in args.memory_segment:
            offset_text, _, path_text = item.partition(":")
            segments.append(
                {
                    "offset": int(offset_text),
                    "hex": Path(path_text).read_text(encoding="utf-8").strip(),
                }
            )
        observation, vm = tools.run_with_vm(
            source,
            memory_bytes=args.memory_bytes,
            max_steps=args.max_steps,
            segments=segments,
        )
        if args.dump_registers:
            observation["register_values"] = tools.register_values(vm)
        if args.dump_memory:
            start, length = args.dump_memory
            observation["memory_hex"] = tools.memory_hexdump(vm, start, length)
        if args.compact:
            observation = tools.compact_observation(observation) | {
                k: v
                for k, v in observation.items()
                if k in ("register_values", "memory_hex")
            }
        if args.trace_file:
            trace_events = tools.trace(source, max_steps=args.max_steps or 1000)
            args.trace_file.write_text(
                json.dumps(trace_events, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(
            json.dumps(
                observation, ensure_ascii=False, indent=None if args.compact else 2
            )
        )
        return 0
    if command == "stats":
        result = tools.stats(source)
        if args.by_category:
            result["by_category"] = tools.count_by_category(result["mnemonics"])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if command == "memory":
        from . import core_memory

        result = core_memory.estimate_memory(source)
        if args.format == "text":
            print(f"memory_bytes\t{result['memory_bytes']}")
            print(f"fits\t{'yes' if result['fits'] else 'no'}")
            print(f"exact\t{'yes' if result['exact'] else 'no'}")
            print(f"dynamic_accesses\t{result['dynamic_accesses']}")
            print(f"default_memory_bytes\t{result['default_memory_bytes']}")
            return 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if command == "complexity":
        from . import core_complexity

        report = core_complexity.complexity_report(source)
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"instructions={report['instructions']} "
                f"branches={report['branches']} jumps={report['jumps']}"
            )
        return 0
    if command == "unused-labels":
        from . import core_unused_label

        if args.strip:
            print(core_unused_label.strip_unused_labels(source), end="")
        else:
            for name in core_unused_label.find_unused_labels(source):
                print(name)
        return 0
    if command == "label-distance":
        from . import core_label_distance

        rows = core_label_distance.farthest(
            core_label_distance.label_distances(source), args.top
        )
        if args.format == "json":
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for row in rows:
                distance = "null" if row["distance"] is None else row["distance"]
                print(f"{row['from_pc']}\t{row['to_label']}\t{distance}")
        return 0
    results = {
        "check": lambda: tools.check(source),
        "trace": lambda: tools.trace(source, max_steps=args.max_steps),
    }
    print(json.dumps(results[command](), ensure_ascii=False, indent=2))
    return 0


CONFORMANCE_TOOL_COMMANDS = {
    "list",
    "show",
    "stats",
    "new",
    "diff",
    "export",
    "duplicates",
    "coverage",
    "validate",
}


# {"責務": "既定のケースディレクトリを返す（CLIの既定値に使う）", "処理": ["リポジトリのexamples/conformance/casesを指す"], "引数": [], "戻り値": ["Path"], "副作用": [], "エラー": []}
def argparse_default_cases() -> Path:
    return Path(__file__).resolve().parents[1] / "examples/conformance/cases"


# {"責務": "conformanceの開発者向けコマンドを実行し、結果を標準出力へ書く", "処理": ["サブコマンドごとにconformance_toolsを呼ぶ", "結果をJSONまたは表・差分で出す", "検査で問題があれば1を返す"], "引数": ["args: 解析済みの引数"], "戻り値": ["終了コード"], "副作用": ["標準出力へ書く", "newの--writeならケースファイルを書く"], "エラー": ["不正なケースはValueErrorとして呼出し側が扱う"]}
def _run_conformance_tool(args) -> int:
    from . import conformance_tools as tools

    command = args.conformance_command
    if command == "validate":
        problems = tools.validate(args.cases)
        for problem in problems:
            print(f"FAIL {problem}")
        if not problems:
            print("ok: every case loads and ids are unique")
        return 1 if problems else 0
    cases = tools.load_dir(args.cases)
    if command == "list":
        print(
            json.dumps(
                tools.list_cases(cases, category=args.category, profile=args.profile),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if command == "show":
        print(json.dumps(tools.show(cases, args.key), ensure_ascii=False, indent=2))
        return 0
    if command == "stats":
        print(json.dumps(tools.stats(cases), ensure_ascii=False, indent=2))
        return 0
    if command == "export":
        print(tools.export_markdown(cases), end="")
        return 0
    if command == "duplicates":
        print(json.dumps(tools.duplicate_sources(cases), ensure_ascii=False, indent=2))
        return 0
    if command == "coverage":
        print(json.dumps(tools.basis_coverage(cases), ensure_ascii=False, indent=2))
        return 0
    if command == "diff":
        target = next(
            (c for c in cases if c.id == args.key or c.path.name == args.key), None
        )
        if target is None:
            print(f"no conformance case named {args.key!r}", file=sys.stderr)
            return 2
        passed, difference = tools.diff_case(target)
        print(difference if difference else "no difference")
        return 0 if passed else 1
    if command == "new":
        data = tools.new_case(
            args.case_id,
            args.source.read_text(encoding="utf-8"),
            category=args.category,
            description=args.description,
            memory_bytes=args.memory_bytes,
            max_steps=args.max_steps,
        )
        if args.write:
            path = args.cases / tools.file_name_for(args.case_id)
            tools.write_case(path, data)
            print(f"wrote {path}")
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    raise AssertionError(command)


# {"責務": "assam CLIの引数を解釈して各コマンドを実行する", "処理": ["引数を解析する", "廃止したDraftの指定を移行案内つきで拒否する", "コマンドごとの処理を呼ぶ", "利用者向けの失敗を標準エラーの診断にする"], "引数": ["argv: 引数の一覧(省略時はsys.argv)"], "戻り値": ["終了コード(成功0、失敗2)"], "副作用": ["ファイルの読み書きと標準出力・標準エラーへの出力"], "エラー": ["引数の構文誤りはargparseがSystemExitを送出する"]}
def main(argv=None):
    parser = argparse.ArgumentParser(prog="assam")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run an Assam program file")
    run.add_argument("file", type=Path)
    run.add_argument("--json", action="store_true")
    run.add_argument("--profile", choices=("core", "full"))
    convert = sub.add_parser("json", help="convert a source to JSON")
    convert.add_argument("source", type=Path)
    convert.add_argument("-o", "--output", type=Path)
    convert.add_argument(
        "--profile",
        choices=("core",),
        help="validate and mark the output as Assam Core",
    )
    convert.add_argument(
        "--core-version",
        help="Assam Core version for --profile core (only 1, the default)",
    )
    convert.add_argument(
        "--spelling",
        choices=("short", "full"),
        default="short",
        help="Core v1 spelling: short canonical names or full names such as addition (requires --profile core)",
    )
    core = sub.add_parser("core", help="developer tools for Core v1 text")
    core_sub = core.add_subparsers(dest="core_command", required=True)

    def _core_file(name, help_text):
        # {"責務": "core系コマンドに共通の入力ファイル引数を付ける", "処理": ["サブコマンドを作る", "入力ファイルを必須にする"], "引数": ["name: コマンド名", "help_text: 説明"], "戻り値": ["サブコマンドのparser"], "副作用": [], "エラー": []}
        command = core_sub.add_parser(name, help=help_text)
        command.add_argument("file", type=Path)
        return command

    core_check = _core_file("check", "check Core v1 syntax and print counts (JSON)")
    core_check.add_argument(
        "--json-diagnostics",
        action="store_true",
        help="on a syntax error, print every diagnostic as JSON on stdout",
    )
    core_fmt = _core_file("fmt", "print the canonical form of Core v1 text")
    core_fmt.add_argument("--spelling", choices=("short", "full"), default="short")
    core_fmt.add_argument(
        "--input-spelling", choices=("short", "full"), default="short"
    )
    core_fmt.add_argument(
        "--check",
        action="store_true",
        help="exit 1 and print nothing if the file is not in canonical form",
    )
    core_run = _core_file("run", "run Core v1 text on the Core VM (JSON observation)")
    core_run.add_argument("--memory-bytes", type=int)
    core_run.add_argument("--max-steps", type=int)
    core_run.add_argument(
        "--trace-file", type=Path, help="also write the trace as JSON"
    )
    core_run.add_argument(
        "--dump-registers", action="store_true", help="add register values"
    )
    core_run.add_argument(
        "--dump-memory",
        nargs=2,
        type=int,
        metavar=("START", "LENGTH"),
        help="add a hex dump of a memory range",
    )
    core_run.add_argument(
        "--memory-segment",
        action="append",
        default=[],
        metavar="OFFSET:HEXFILE",
        help="load a hex text file at an offset (repeatable)",
    )
    core_run.add_argument(
        "--compact", action="store_true", help="print one line of JSON"
    )
    core_step = _core_file("step", "execute N instructions and print the state (JSON)")
    core_step.add_argument("steps", type=int)
    core_trace = _core_file("trace", "print the executed pc and opcode per step (JSON)")
    core_trace.add_argument("--max-steps", type=int, default=1000)
    core_stats = _core_file(
        "stats", "instruction counts and Core v1 basis usage (JSON)"
    )
    core_stats.add_argument(
        "--by-category", action="store_true", help="also count by instruction category"
    )
    core_complexity = _core_file(
        "complexity", "count instructions, branches and jumps (text or JSON)"
    )
    core_complexity.add_argument("--format", choices=("text", "json"), default="text")

    def _positive_int(text: str) -> int:
        # {"責務": "CLIの件数引数を1以上の整数として読む", "処理": ["整数に変換する", "1未満ならargparseの引数エラーにする"], "引数": ["text: コマンドラインの文字列"], "戻り値": ["1以上の整数"], "副作用": [], "エラー": ["整数でない・1未満はargparse.ArgumentTypeError"]}
        value = int(text)
        if value < 1:
            raise argparse.ArgumentTypeError("must be a positive integer")
        return value

    core_label_distance = _core_file(
        "label-distance",
        "list branch label distances in instructions, farthest first (text or JSON)",
    )
    core_label_distance.add_argument(
        "--format", choices=("text", "json"), default="text"
    )
    core_label_distance.add_argument("--top", type=_positive_int, default=10)
    core_unused_labels = _core_file(
        "unused-labels",
        "list labels never referenced by a branch (or strip them with --strip)",
    )
    core_unused_labels.add_argument(
        "--strip", action="store_true", help="print the text without unused labels"
    )
    core_ir_stats = _core_file(
        "ir-stats", "count instructions and labels of an IR JSON file (text or JSON)"
    )
    core_ir_stats.add_argument("--format", choices=("text", "json"), default="text")
    _core_file("ir-check", "check that an IR JSON file has the correct shape")
    core_lint = _core_file("lint", "warn about unused labels and unreachable code")
    core_lint.add_argument(
        "--strict", action="store_true", help="exit 1 if any warning"
    )
    core_lint.add_argument("--format", choices=("json", "text"), default="json")
    core_symbols = _core_file(
        "symbols", "list labels with instruction index and source line (JSON)"
    )
    core_symbols.add_argument(
        "--unused", action="store_true", help="only unused labels"
    )
    core_basis = core_sub.add_parser(
        "basis", help="list the 29 Core v1 instructions and operand kinds"
    )
    core_basis.add_argument("--format", choices=("text", "markdown"), default="text")
    core_explain = core_sub.add_parser(
        "explain", help="explain a diagnostic or lint code"
    )
    core_explain.add_argument("code", nargs="?")
    core_explain.add_argument("--all", action="store_true", help="list every code")
    _core_file(
        "assemble", "expand derived names and print the Core v1 text (canonical)"
    )
    _core_file(
        "disassemble",
        "print the Core v1 text (canonical) of an IR JSON file (inverse of assemble)",
    )
    core_to_ir = _core_file("to-ir", "print the IR (JSON) of Core v1 text")
    core_to_ir.add_argument("--spelling", choices=("short", "full"), default="short")
    core_derived = core_sub.add_parser(
        "derived", help="list the derived names and their operand kinds"
    )
    core_derived.add_argument("--format", choices=("text", "json"), default="text")
    core_expand = core_sub.add_parser(
        "expand", help="expand one derived name into Core v1 base instructions"
    )
    core_expand.add_argument("name", help="derived name, e.g. sub")
    core_watch = _core_file(
        "watch", "record each instruction that changes one register (JSON)"
    )
    core_watch.add_argument("register", type=int)
    core_watch.add_argument("--max-steps", type=int, default=1000)
    core_until = _core_file(
        "until", "run until the instruction index PC is reached (JSON)"
    )
    core_until.add_argument("pc", type=int)
    core_until.add_argument("--max-steps", type=int, default=1000)
    core_compare = core_sub.add_parser(
        "compare", help="compare the observations of two Core v1 texts (JSON)"
    )
    core_compare.add_argument("before", type=Path)
    core_compare.add_argument("after", type=Path)
    core_compare.add_argument("--max-steps", type=int, default=1000)
    core_branch = core_sub.add_parser(
        "branch-coverage",
        help="report whether both paths of each brz/brnz were taken in the conformance cases",
    )
    core_branch.add_argument(
        "dir", nargs="?", type=Path, default=argparse_default_cases()
    )
    core_branch.add_argument("--format", choices=("text", "json"), default="text")
    core_random = core_sub.add_parser(
        "random",
        help="generate a seeded random Core v1 program (text, or a case with --as-case)",
    )
    core_random.add_argument("--seed", type=int, required=True)
    core_random.add_argument("--length", type=int, default=40)
    core_random.add_argument(
        "--as-case",
        metavar="ID",
        help="print a conformance case JSON with the observed expectation",
    )
    core_seed_repro = core_sub.add_parser(
        "seed-repro",
        help="report whether the same seed gives the same text and status (exit 1 on mismatch)",
    )
    core_seed_repro.add_argument("--seed", type=int, required=True)
    core_seed_repro.add_argument("--length", type=int, default=40)
    core_seed_repro.add_argument(
        "--count", type=int, default=1, help="number of seeds from --seed upward"
    )
    core_shrink = _core_file(
        "shrink",
        "shrink a text to the fewest instruction lines that keep the observation",
    )
    shrink_goal = core_shrink.add_mutually_exclusive_group(required=True)
    shrink_goal.add_argument("--status", choices=("halted", "trapped", "limit"))
    shrink_goal.add_argument("--trap", help="trap kind to keep, such as div_by_zero")
    core_shrink.add_argument("--max-steps", type=int, default=10000)
    core_mem = _core_file(
        "memory",
        "estimate whether the program fits the default memory (JSON or text)",
    )
    core_mem.add_argument("--format", choices=("json", "text"), default="json")
    core_density = core_sub.add_parser(
        "density",
        help="per-case instruction count, memory bytes, and bytes per instruction",
    )
    core_density.add_argument(
        "dir", nargs="?", type=Path, default=argparse_default_cases()
    )
    core_density.add_argument("--format", choices=("text", "json"), default="text")
    core_diff = core_sub.add_parser("diff", help="unified diff of two canonical forms")
    core_diff.add_argument("before", type=Path)
    core_diff.add_argument("after", type=Path)
    core_diff.add_argument(
        "--ignore-labels", action="store_true", help="ignore label definition lines"
    )
    core_ir_diff = core_sub.add_parser(
        "ir-diff", help="unified diff of two Core IR JSON files (canonical text)"
    )
    core_ir_diff.add_argument("before", type=Path)
    core_ir_diff.add_argument("after", type=Path)
    c_convert = sub.add_parser(
        "from-c", help="translate the supported C integer subset to ASSAM"
    )
    c_convert.add_argument("source", type=Path)
    c_convert.add_argument("-o", "--output", type=Path)
    conformance = sub.add_parser(
        "conformance", help="run the shared conformance corpus"
    )
    conformance_sub = conformance.add_subparsers(
        dest="conformance_command", required=True
    )
    conformance_run = conformance_sub.add_parser(
        "run", help="run every case and compare with its expectation"
    )
    conformance_run.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "examples/conformance/cases",
        help="case directory",
    )
    conformance_run.add_argument(
        "--impl",
        help="external implementation command; it is called as '<impl> conformance-case <case.json>'",
    )
    conformance_run.add_argument("--format", choices=("text", "json"), default="text")
    conformance_run.add_argument(
        "--filter", help="only cases whose id contains this text"
    )
    conformance_run.add_argument("--only-failed", action="store_true")

    def _conformance_dir(command):
        # {"責務": "conformance系コマンドに共通のケースディレクトリ引数を付ける", "処理": ["--casesを付ける"], "引数": ["command: サブコマンドのparser"], "戻り値": [], "副作用": [], "エラー": []}
        command.add_argument("--cases", type=Path, default=argparse_default_cases())

    for name, help_text in (
        ("list", "list cases (optionally by --category or --profile)"),
        ("show", "print one case by id or file name"),
        ("stats", "count cases by category, profile, and expected result"),
        ("new", "create a case from a Core v1 text file, filling the expectation"),
        ("diff", "show expected and actual differences for one case"),
        ("export", "print the case table as Markdown"),
        ("duplicates", "list cases whose sources are the same"),
        ("coverage", "basis instructions used or unused by execution cases"),
        ("validate", "load every case and report problems"),
    ):
        command = conformance_sub.add_parser(name, help=help_text)
        _conformance_dir(command)
        if name == "list":
            command.add_argument("--category")
            command.add_argument("--profile")
        if name in ("show", "diff"):
            command.add_argument("key")
        if name == "new":
            command.add_argument("case_id")
            command.add_argument("source", type=Path)
            command.add_argument(
                "--category", choices=("parse", "execution"), default="execution"
            )
            command.add_argument("--description", default="")
            command.add_argument("--memory-bytes", type=int, default=4096)
            command.add_argument("--max-steps", type=int, default=10000)
            command.add_argument(
                "--write", action="store_true", help="write the case file into --cases"
            )
    conformance_translate = conformance_sub.add_parser(
        "translate",
        help="expand translation cases with the target tables and compare with expected",
    )
    conformance_translate.add_argument(
        "--cases",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "examples/conformance/translation",
        help="translation case directory",
    )
    conformance_translate.add_argument(
        "--update",
        action="store_true",
        help="rewrite expected of failing cases with the actual expansion",
    )
    conformance_translate.add_argument(
        "--format", choices=("text", "json"), default="text"
    )
    conformance_timing = conformance_sub.add_parser(
        "timing", help="time each case and list the slowest first"
    )
    conformance_timing.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=argparse_default_cases(),
        metavar="DIR",
        help="case directory",
    )
    conformance_timing.add_argument(
        "--top", type=int, default=10, help="how many of the slowest cases to show"
    )
    conformance_timing.add_argument(
        "--format", choices=("text", "json"), default="text"
    )
    conformance_case = sub.add_parser(
        "conformance-case",
        help="run one conformance case with this implementation and print the observation",
    )
    conformance_case.add_argument("case", type=Path)
    analyze = sub.add_parser(
        "analyze", help="show static instruction and control-flow analysis"
    )
    analyze.add_argument("file", type=Path)
    analyze.add_argument("--ir-json", action="store_true")
    analyze.add_argument("--profile", choices=("core", "full", "core-v1"))
    analyze.add_argument("--format", choices=("text", "json"), default="text")
    target_list = sub.add_parser(
        "target-list", help="list the target mapping tables in a directory"
    )
    target_list.add_argument(
        "directory", type=Path, nargs="?", default=Path("examples/targets")
    )
    target_coverage = sub.add_parser(
        "target-coverage-md",
        help="print the implemented/uncovered coverage of the target mappings as Markdown",
    )
    target_coverage.add_argument(
        "directory", type=Path, nargs="?", default=Path("examples/targets")
    )
    target_matrix = sub.add_parser(
        "target-matrix",
        help="print the per-instruction yes/no matrix of Core v1 instructions by target",
    )
    target_matrix.add_argument(
        "directory", type=Path, nargs="?", default=Path("examples/targets")
    )
    target_matrix.add_argument(
        "--format", choices=("markdown", "json"), default="markdown"
    )
    target_diff = sub.add_parser(
        "target-diff", help="compare two target mappings by basis instruction"
    )
    target_diff.add_argument("before", type=Path)
    target_diff.add_argument("after", type=Path)
    target_diff.add_argument("--format", choices=("json", "markdown"), default="json")
    target_show = sub.add_parser(
        "target-show", help="summarize a target mapping (target, resources, variants)"
    )
    target_show.add_argument("mapping", type=Path)
    target_show.add_argument("--format", choices=("text", "json"), default="json")
    target_show.add_argument(
        "--mnemonic", help="show the variants of one basis instruction"
    )
    target_expand = sub.add_parser(
        "target-expand", help="expand a basis Core v1 text into target instructions"
    )
    target_expand.add_argument("mapping", type=Path)
    target_expand.add_argument("file", type=Path)
    target_isa = sub.add_parser(
        "target-isa-summary",
        help="count tables, implemented and uncovered basis instructions per ISA",
    )
    target_isa.add_argument(
        "directory", type=Path, nargs="?", default=Path("examples/targets")
    )
    target_isa.add_argument("--format", choices=("text", "markdown"), default="text")
    target_unsupported = sub.add_parser(
        "target-unsupported",
        help="list the basis Core v1 instructions each mapping table does not support",
    )
    target_unsupported.add_argument(
        "directory", type=Path, nargs="?", default=Path("examples/targets")
    )
    target_unsupported.add_argument(
        "--format", choices=("text", "json"), default="text"
    )
    schema_show = sub.add_parser(
        "schema-show", help="show the declared version and fields of each JSON schema"
    )
    schema_show.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        # 廃止したDraftは、入力の解析より先に移行案内を出して拒否する
        if args.command in ("run", "analyze") and args.profile == "core":
            raise ValueError(DRAFT_REMOVED_MESSAGE)
        if args.command == "run":
            p = (
                read(args.file)
                if args.json
                else parse_program(args.file.read_text(encoding="utf-8"))
            )
            print(VM(p, profile=args.profile).run())
        elif args.command == "json":
            if args.core_version == "draft":
                raise ValueError(DRAFT_REMOVED_MESSAGE)
            if args.core_version not in (None, "1"):
                raise ValueError(
                    f"unsupported --core-version: {args.core_version!r} (only 1)"
                )
            if args.core_version and args.profile != "core":
                raise ValueError("--core-version requires --profile core")
            if args.spelling != "short" and args.profile != "core":
                raise ValueError("--spelling requires --profile core")
            if args.profile == "core":
                # BOMや不正なUTF-8を診断にするためbytesのまま渡す
                program = CoreParser(spelling=args.spelling).parse(
                    args.source.read_bytes()
                )
            else:
                program = parse_program(args.source.read_text(encoding="utf-8"))
            output = program.to_json()
            if args.output:
                args.output.write_text(output + "\n", encoding="utf-8")
            else:
                print(output)
        elif args.command == "conformance-case":
            from .conformance_case import ConformanceCase
            from .conformance_runner import observe_python

            # 出力先の文字コードに依存しないよう、JSONはASCIIのまま出す
            print(json.dumps(observe_python(ConformanceCase.load(args.case))))
        elif (
            args.command == "conformance"
            and args.conformance_command in CONFORMANCE_TOOL_COMMANDS
        ):
            return _run_conformance_tool(args)
        elif args.command == "conformance" and args.conformance_command == "translate":
            from .conformance_translation import run_translation_dir

            report = run_translation_dir(args.cases, update=args.update)
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(
                    f"translate: {report['passed']}/{report['total']} passed, {report['failed']} failed, {report['updated']} updated"
                )
                for item in report["results"]:
                    if item["status"] != "passed":
                        print(f"  {item['status']}: {item['id']}")
            # 更新した実行は成功扱いにしない(再実行で0になれば確認済み)
            return 0 if report["failed"] == 0 and report["updated"] == 0 else 1
        elif args.command == "conformance" and args.conformance_command == "timing":
            from .conformance_timing import time_cases

            report = time_cases(args.directory, top=args.top)
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                for item in report:
                    print(f"{item['seconds']:.6f}s {item['case']}")
            return 0
        elif args.command == "conformance":
            from .conformance_runner import ConformanceRunner

            if args.filter or args.only_failed:
                from . import conformance_tools

                report = conformance_tools.run_selected(
                    conformance_tools.load_dir(args.cases),
                    substring=args.filter,
                    only_failed=args.only_failed,
                    impl=args.impl,
                )
            else:
                report = ConformanceRunner(impl=args.impl).run_directory(args.cases)
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(
                    f"conformance: {report['passed']}/{report['total']} passed, {report['failed']} failed"
                )
                for item in report["results"]:
                    if item["status"] != "passed":
                        print(f"  {item['status']}: {item['id']}")
            return 0 if report["failed"] == 0 else 1
        elif args.command == "core":
            from . import core_tools

            return _run_core(args, core_tools)
        elif args.command == "from-c":
            translator = CTranslator()
            output = translator.to_source(
                translator.translate(args.source.read_text(encoding="utf-8"))
            )
            if args.output:
                args.output.write_text(output, encoding="utf-8")
            else:
                print(output, end="")
        elif args.command == "target-list":
            from . import target_tools

            rows = target_tools.list_tables(args.directory)
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        elif args.command == "target-coverage-md":
            from . import target_tools

            # 表の末尾に改行があるので、print の改行は付けない
            print(target_tools.coverage_markdown(args.directory), end="")
        elif args.command == "target-matrix":
            from . import target_matrix

            if args.format == "json":
                print(
                    json.dumps(
                        target_matrix.matrix_rows(args.directory),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                # 表の末尾に改行があるので、print の改行は付けない
                print(target_matrix.matrix_markdown(args.directory), end="")
        elif args.command == "target-diff":
            from . import target_tools

            result = target_tools.diff_mappings(
                target_tools.load_mapping(args.before),
                target_tools.load_mapping(args.after),
            )
            if args.format == "markdown":
                print(target_tools.impact_markdown(result))
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            if any(result.values()):
                return 1
        elif args.command == "target-show":
            from . import target_tools

            mapping = target_tools.load_mapping(args.mapping)
            if args.mnemonic:
                detail = target_tools.mnemonic_detail(mapping, args.mnemonic)
                print(json.dumps(detail, ensure_ascii=False, indent=2))
                return 0
            report = target_tools.summary(mapping)
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(
                    f"{report['architecture']} {report['profile']}: {report['core_instructions']} Core instruction(s), uncovered {len(report['uncovered_core_instructions'])}"
                )
        elif args.command == "target-expand":
            from . import target_tools

            rows = target_tools.expand_text(
                target_tools.load_mapping(args.mapping),
                args.file.read_text(encoding="utf-8"),
            )
            for row in rows:
                print(
                    f"{row['source_index']}\t{row['opcode']}\t{', '.join(row['operands'])}"
                )
        elif args.command == "target-isa-summary":
            from . import target_tools

            rows = target_tools.isa_summary(args.directory)
            if args.format == "markdown":
                print(target_tools.format_isa_markdown(rows))
            else:
                print(target_tools.format_isa_text(rows))
        elif args.command == "target-unsupported":
            from . import target_tools

            rows = target_tools.unsupported_report(args.directory)
            if args.format == "json":
                print(json.dumps(rows, ensure_ascii=False, indent=2))
            else:
                print(target_tools.format_unsupported_text(rows))
        elif args.command == "schema-show":
            from . import schema_tools

            rows = schema_tools.list_schemas()
            if args.format == "json":
                print(json.dumps(rows, ensure_ascii=False, indent=2))
            else:
                print(schema_tools.format_text(rows))
        else:
            program = (
                read(args.file)
                if args.ir_json
                else parse_program(args.file.read_text(encoding="utf-8"))
            )
            analyzer = ProgramAnalyzer()
            report = analyzer.analyze(program, profile=args.profile)
            print(
                json.dumps(report, ensure_ascii=False, indent=2)
                if args.format == "json"
                else analyzer.format_text(report)
            )
    except CoreSyntaxError as exc:
        print(
            f"assam: error: Core v1 source has {len(exc.diagnostics)} diagnostic(s)",
            file=sys.stderr,
        )
        for diagnostic in exc.diagnostics:
            print(json.dumps(diagnostic.to_dict()), file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"assam: error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
