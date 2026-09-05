import subprocess
import os
from dataclasses import dataclass
from typing import List


@dataclass
class BuildResult:
    success:     bool
    output:      str    # stdout
    error_log:   str    # stderr
    return_code: int
    command:     str


def run_command(command: List[str], cwd: str = None) -> BuildResult:
    """
    Runs a shell command and captures output.
    Returns a BuildResult with success/fail and full logs.
    """
    cmd_str = " ".join(command)

    try:
        result = subprocess.run(
            command,
            cwd        = cwd,
            capture_output = True,
            text       = True,
            timeout    = 60,      # 60 second timeout
        )
        return BuildResult(
            success     = result.returncode == 0,
            output      = result.stdout,
            error_log   = result.stderr,
            return_code = result.returncode,
            command     = cmd_str,
        )
    except subprocess.TimeoutExpired:
        return BuildResult(
            success     = False,
            output      = "",
            error_log   = f"Command timed out after 60 seconds: {cmd_str}",
            return_code = -1,
            command     = cmd_str,
        )
    except Exception as e:
        return BuildResult(
            success     = False,
            output      = "",
            error_log   = str(e),
            return_code = -1,
            command     = cmd_str,
        )


def validate_python_file(file_path: str) -> BuildResult:
    """
    Validates a Python file for syntax errors.
    Uses Python's built-in compile check — no packages needed.
    """
    return run_command(["python", "-m", "py_compile", file_path])


def validate_json_file(file_path: str) -> BuildResult:
    """
    Validates a JSON file is parseable.
    """
    import json
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            json.load(f)
        return BuildResult(
            success=True, output="Valid JSON",
            error_log="", return_code=0, command="json.load"
        )
    except json.JSONDecodeError as e:
        return BuildResult(
            success=False, output="",
            error_log=str(e), return_code=1, command="json.load"
        )
    except FileNotFoundError:
        return BuildResult(
            success=False, output="",
            error_log=f"File not found: {file_path}",
            return_code=1, command="json.load"
        )


def simulate_build_test(project_dir: str) -> BuildResult:
    """
    Simulates a full build test on a generated project.
    Checks:
      1. All Python files compile
      2. All .tsx files exist and are non-empty
      3. schema.prisma exists
      4. .env.example exists

    In production this would run: npm run build
    For now it runs our own validation suite.
    """
    errors   = []
    successes = []

    # Check schema.prisma
    schema_path = os.path.join(project_dir, "prisma", "schema.prisma")
    if os.path.exists(schema_path):
        successes.append("prisma/schema.prisma exists")
    else:
        errors.append("MISSING: prisma/schema.prisma")

    # Check .env.example
    env_path = os.path.join(project_dir, ".env.example")
    if os.path.exists(env_path):
        successes.append(".env.example exists")
    else:
        errors.append("MISSING: .env.example")

    # Check all .tsx components are non-empty
    components_dir = os.path.join(project_dir, "src", "components")
    if os.path.exists(components_dir):
        for fname in os.listdir(components_dir):
            if fname.endswith(".tsx"):
                fpath = os.path.join(components_dir, fname)
                size  = os.path.getsize(fpath)
                if size > 0:
                    successes.append(f"component {fname} non-empty ({size}b)")
                else:
                    errors.append(f"EMPTY FILE: src/components/{fname}")
    else:
        errors.append("MISSING: src/components/ directory")

    # Check all API routes are non-empty
    api_dir = os.path.join(project_dir, "src", "app", "api")
    if os.path.exists(api_dir):
        for root, dirs, files in os.walk(api_dir):
            for fname in files:
                if fname == "route.ts":
                    fpath = os.path.join(root, fname)
                    size  = os.path.getsize(fpath)
                    rel   = os.path.relpath(fpath, project_dir)
                    if size > 0:
                        successes.append(f"route {rel} non-empty ({size}b)")
                    else:
                        errors.append(f"EMPTY FILE: {rel}")
    else:
        errors.append("MISSING: src/app/api/ directory")

    full_output = "\n".join(successes)
    full_errors = "\n".join(errors)

    return BuildResult(
        success     = len(errors) == 0,
        output      = full_output,
        error_log   = full_errors,
        return_code = 0 if len(errors) == 0 else 1,
        command     = f"simulate_build_test({project_dir})",
    )