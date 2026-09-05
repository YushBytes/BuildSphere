import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class ParsedError:
    error_type:   str        # e.g. "SyntaxError", "TypeError"
    error_message: str       # human readable message
    file_path:    Optional[str]   # which file caused it
    line_number:  Optional[int]   # which line
    raw_log:      str        # full original error text


def parse_error_log(raw_log: str) -> ParsedError:
    """
    Takes a raw error/traceback string.
    Returns a structured ParsedError with file, line, and message.
    """

    error_type    = "UnknownError"
    error_message = raw_log[:300]
    file_path     = None
    line_number   = None

    # ── Detect Python errors ───────────────────────────────────
    python_patterns = [
        r"(SyntaxError|TypeError|ValueError|ImportError|"
        r"ModuleNotFoundError|AttributeError|KeyError|"
        r"IndentationError|NameError|RuntimeError): (.+)",
    ]
    for pattern in python_patterns:
        match = re.search(pattern, raw_log)
        if match:
            error_type    = match.group(1)
            error_message = match.group(2).strip()
            break

    # ── Detect TypeScript / Next.js errors ────────────────────
    ts_patterns = [
        r"Type error: (.+)",
        r"error TS\d+: (.+)",
        r"SyntaxError: (.+)",
        r"Cannot find module '(.+)'",
        r"Property '(.+)' does not exist",
        r"Expected \d+ arguments, but got \d+",
    ]
    for pattern in ts_patterns:
        match = re.search(pattern, raw_log)
        if match:
            error_type    = "TypeScriptError"
            error_message = match.group(0).strip()
            break

    # ── Detect Prisma errors ───────────────────────────────────
    if "prisma" in raw_log.lower():
        prisma_match = re.search(
            r"(Error: .+|Invalid .+|Unknown .+)", raw_log
        )
        if prisma_match:
            error_type    = "PrismaError"
            error_message = prisma_match.group(1).strip()

    # ── Extract file path ──────────────────────────────────────
    file_patterns = [
        r'File "(.+\.py)", line (\d+)',           # Python
        r'at (.+\.tsx?):(\d+):\d+',               # TypeScript
        r'\./(.+\.tsx?)\((\d+),\d+\)',             # Next.js
        r'error in (.+\.tsx?)',                    # webpack
        r'→  (.+\.prisma)',                        # Prisma
    ]
    for pattern in file_patterns:
        match = re.search(pattern, raw_log)
        if match:
            file_path = match.group(1)
            if match.lastindex >= 2:
                try:
                    line_number = int(match.group(2))
                except ValueError:
                    pass
            break

    return ParsedError(
        error_type    = error_type,
        error_message = error_message,
        file_path     = file_path,
        line_number   = line_number,
        raw_log       = raw_log,
    )


def summarize_error(parsed: ParsedError) -> str:
    """
    Creates a short human-readable summary for logging.
    """
    parts = [f"[{parsed.error_type}] {parsed.error_message}"]
    if parsed.file_path:
        parts.append(f"File: {parsed.file_path}")
    if parsed.line_number:
        parts.append(f"Line: {parsed.line_number}")
    return " | ".join(parts)