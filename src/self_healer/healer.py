import os
import re
import time
from .error_parser import parse_error_log, summarize_error
from .build_runner import simulate_build_test

MAX_RETRIES = 3
RETRY_DELAY = 1


def _make_component_content(component_name):
    lines = [
        '"use client"',
        "",
        "import { useState } from 'react'",
        "",
        "// Auto-healed by LaunchPad AI Self-Healer",
        f"export default function {component_name}() {{",
        "  const [data, setData] = useState([])",
        "",
        "  return (",
        '    <div className="p-4">',
        f'      <h2 className="text-xl font-semibold mb-4">{component_name}</h2>',
        '      <p className="text-gray-500">',
        "        This component was auto-restored by the LaunchPad self-healer.",
        "      </p>",
        "    </div>",
        "  )",
        "}",
        "",
    ]
    return "\n".join(lines)


def _local_fix(error_log, project_dir, parsed):
    # Fix 1: Empty component file
    if "EMPTY FILE" in error_log:
        match = re.search(r"src/components/(\w+)\.tsx", error_log)
        if match:
            component_name = match.group(1)
            file_path      = f"src/components/{component_name}.tsx"
            fixed_content  = _make_component_content(component_name)
            return {
                "file_path":     file_path,
                "fixed_content": fixed_content,
                "description":   f"Restored empty {component_name} with default template",
            }

    # Fix 2: Missing prisma schema
    if "MISSING: prisma/schema.prisma" in error_log:
        content = "\n".join([
            "generator client {",
            '  provider = "prisma-client-js"',
            "}",
            "",
            "datasource db {",
            '  provider = "postgresql"',
            '  url      = env("DATABASE_URL")',
            "}",
            "",
            "model User {",
            "  id        String   @id @default(cuid())",
            "  email     String   @unique",
            "  name      String?",
            "  createdAt DateTime @default(now())",
            "}",
            "",
        ])
        return {
            "file_path":     "prisma/schema.prisma",
            "fixed_content": content,
            "description":   "Restored missing schema.prisma",
        }

    # Fix 3: Missing env example
    if "MISSING: .env.example" in error_log:
        content = "\n".join([
            "# Auto-restored by LaunchPad AI Self-Healer",
            'DATABASE_URL="postgresql://user:password@localhost:5432/myapp"',
            'GOOGLE_CLIENT_ID="your_google_client_id"',
            'GOOGLE_CLIENT_SECRET="your_google_client_secret"',
            'STRIPE_SECRET_KEY="your_stripe_secret_key"',
            'NEXTAUTH_SECRET="your_nextauth_secret"',
            'NEXTAUTH_URL="http://localhost:3000"',
            "",
        ])
        return {
            "file_path":     ".env.example",
            "fixed_content": content,
            "description":   "Restored missing .env.example",
        }

    # Fix 4: Missing components directory
    if "MISSING: src/components/" in error_log:
        return {
            "file_path":     "src/components/index.tsx",
            "fixed_content": "// Auto-generated index\nexport {}\n",
            "description":   "Created missing components directory",
        }

    # Fix 5: Missing API directory
    if "MISSING: src/app/api/" in error_log:
        content = "\n".join([
            'import { NextResponse } from "next/server"',
            "export async function GET() {",
            '  return NextResponse.json({ status: "ok" })',
            "}",
            "",
        ])
        return {
            "file_path":     "src/app/api/health/route.ts",
            "fixed_content": content,
            "description":   "Created missing API directory with health check",
        }

    return None


def _apply_fix(fix, project_dir):
    file_path     = fix.get("file_path", "")
    fixed_content = fix.get("fixed_content", "")

    if not file_path or not fixed_content:
        raise ValueError("Fix missing file_path or fixed_content")

    full_path = os.path.join(project_dir, file_path)
    os.makedirs(os.path.dirname(full_path), exist_ok=True)

    if os.path.exists(full_path):
        backup_path = full_path + ".backup"
        with open(full_path, "r", encoding="utf-8") as f:
            original = f.read()
        with open(backup_path, "w", encoding="utf-8") as f:
            f.write(original)

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(fixed_content)


def inject_bug(project_dir):
    components_dir = os.path.join(project_dir, "src", "components")
    if os.path.exists(components_dir):
        files = [f for f in os.listdir(components_dir) if f.endswith(".tsx")]
        if files:
            target = os.path.join(components_dir, files[0])
            with open(target, "w", encoding="utf-8") as f:
                f.write("")
            print(f"  Bug injected: emptied {target}")
            return target
    return None


def _make_report(success, attempts, project_dir, log):
    return {
        "success":     success,
        "attempts":    attempts,
        "project_dir": project_dir,
        "healing_log": log,
        "status":      "healed" if success else "failed_to_heal",
    }


def heal_project(project_dir):
    print(f"\n  Starting self-healing for: {project_dir}")
    print(f"  Max attempts: {MAX_RETRIES}\n")

    healing_log = []
    attempt     = 0

    while attempt < MAX_RETRIES:
        attempt += 1
        print(f"  -- Attempt {attempt}/{MAX_RETRIES} --")
        print(f"  Running build test...")

        build_result = simulate_build_test(project_dir)

        if build_result.success:
            print(f"  + Build PASSED on attempt {attempt}")
            healing_log.append({
                "attempt": attempt,
                "status":  "passed",
                "message": "Build passed successfully",
            })
            return _make_report(True, attempt, project_dir, healing_log)

        print(f"  X Build FAILED")
        print(f"  Error log:\n    {build_result.error_log[:200]}")

        parsed  = parse_error_log(build_result.error_log)
        summary = summarize_error(parsed)
        print(f"  Parsed: {summary}")
        print(f"  Running local auto-patch (no API needed)...")

        try:
            fix = _local_fix(build_result.error_log, project_dir, parsed)

            if fix:
                _apply_fix(fix, project_dir)
                healing_log.append({
                    "attempt":  attempt,
                    "status":   "patched",
                    "error":    summary,
                    "fix_file": fix.get("file_path"),
                    "fix_desc": fix.get("description"),
                })
                print(f"  + Patch applied: {fix.get('description')}")
                time.sleep(RETRY_DELAY)
            else:
                healing_log.append({
                    "attempt": attempt,
                    "status":  "no_fix",
                    "error":   summary,
                })
                print(f"  X No fix pattern matched")

        except Exception as e:
            print(f"  X Patch error: {e}")
            healing_log.append({
                "attempt": attempt,
                "status":  "patch_error",
                "error":   str(e),
            })
            time.sleep(RETRY_DELAY)

    print(f"\n  X Could not heal after {MAX_RETRIES} attempts")
    return _make_report(False, attempt, project_dir, healing_log)
