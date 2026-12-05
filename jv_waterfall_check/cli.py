import json
import sys
from typing import Callable, List, NamedTuple, Optional, TextIO

from .calc import money
from .checks import evaluate
from .load import parse_document
from .model import MAX_FILE_BYTES, Finding, InputError

USAGE = "expected [--json] FILE..."
Reader = Callable[[str], bytes]
NL = chr(10)


class Options(NamedTuple):
    as_json: bool
    files: List[str]


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")
    if len(data) > MAX_FILE_BYTES:
        raise InputError("the file is larger than %d bytes" % MAX_FILE_BYTES)
    return data


def parse_args(argv: List[str]) -> Options:
    as_json = False
    files: List[str] = []
    for arg in argv:
        if arg == "--json" and not as_json:
            as_json = True
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
    if not files:
        raise InputError(USAGE)
    return Options(as_json, files)


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    found: List[Finding] = []
    table: List[str] = []
    rows: List[dict] = []
    days = 0
    try:
        options = parse_args(argv)
        for path in options.files:
            current = path
            document = parse_document(reader(path))
            result = evaluate(document, path)
            found.extend(result.findings)
            for group in result.groups:
                for day in group.results:
                    days += 1
                    prefix = "%s:%s:%s" % (path, group.label, day.day.isoformat())
                    for tier in day.rows:
                        table.append("%s tier %d %s: lp=%s gp=%s" % (prefix, tier.index, tier.kind, money(tier.lp), money(tier.gp)))
                        rows.append({"file": path, "deal": group.label, "date": day.day.isoformat(), "tier": tier.index, "type": tier.kind,
                                     "lp": money(tier.lp), "gp": money(tier.gp)})
    except (InputError, ArithmeticError) as problem:
        err.write("error: %s%s%s" % (current + ": " if current else "", problem if isinstance(problem, InputError) else "a number is out of range", NL))
        return 2
    errors = sum(1 for f in found if f.severity == "error")
    warnings = sum(1 for f in found if f.severity == "warning")
    line = "files: %d, distributions: %d, errors: %d, warnings: %d" % (len(options.files), days, errors, warnings)
    if options.as_json:
        items = [{"file": f.file, "deal": f.deal, "date": f.day, "check": f.check, "severity": f.severity, "message": f.message} for f in found]
        out.write(json.dumps({"summary": line, "findings": items, "tiers": rows}, indent=2) + NL)
    else:
        text = "".join("%s:%s:%s %s %s: %s" % (f.file, f.deal, f.day, f.check, f.severity, f.message) + NL for f in found)
        out.write(text + "".join(t + NL for t in table) + line + NL)
    return 1 if errors else 0

def main_cli():
    import sys
    return main(sys.argv[1:])
