from src.self_healer.error_parser import parse_error_log, summarize_error


def test_parses_python_error():
    log = 'File "app.py", line 42, in run\nModuleNotFoundError: No module named \'stripe\''
    parsed = parse_error_log(log)
    assert parsed.error_type == "ModuleNotFoundError"
    assert "stripe" in parsed.error_message
    assert parsed.file_path == "app.py"
    assert parsed.line_number == 42


def test_parses_typescript_error():
    log = "Type error: Property 'foo' does not exist on type 'Bar'."
    parsed = parse_error_log(log)
    assert parsed.error_type == "TypeScriptError"


def test_parses_prisma_error():
    # error_parser's file pattern for Prisma expects an arrow followed by
    # two spaces (`→  path`), matching Prisma CLI's own output format.
    log = "Error: Invalid prisma schema\n→  prisma/schema.prisma\nUnknown field 'xyz'"
    parsed = parse_error_log(log)
    assert parsed.error_type == "PrismaError"
    assert parsed.file_path == "prisma/schema.prisma"


def test_unrecognized_error_falls_back_to_unknown():
    parsed = parse_error_log("something completely unstructured happened")
    assert parsed.error_type == "UnknownError"


def test_summarize_error_includes_file_and_line():
    log = 'File "x.py", line 7, in f\nValueError: bad'
    summary = summarize_error(parse_error_log(log))
    assert "ValueError" in summary
    assert "x.py" in summary
    assert "7" in summary
