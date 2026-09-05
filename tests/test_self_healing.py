import os

from src.self_healer.build_runner import simulate_build_test
from src.self_healer.healer import heal_project


def _write(path, content=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _inject_bug(project_dir):
    """
    Test-only helper (moved out of production `src/self_healer/healer.py`,
    which never called it): empties the first .tsx component file so we can
    verify the self-healer actually detects and repairs real breakage.
    """
    components_dir = os.path.join(project_dir, "src", "components")
    files = [f for f in os.listdir(components_dir) if f.endswith(".tsx")]
    target = os.path.join(components_dir, files[0])
    with open(target, "w", encoding="utf-8") as f:
        f.write("")
    return target


def _make_complete_project(root):
    _write(os.path.join(root, "prisma", "schema.prisma"), "model User {}\n")
    _write(os.path.join(root, ".env.example"), "DATABASE_URL=\n")
    _write(os.path.join(root, "src", "components", "LoginButton.tsx"), "export default function LoginButton() { return null }\n")
    _write(os.path.join(root, "src", "app", "api", "auth", "route.ts"), "export async function GET() {}\n")


def test_simulate_build_test_flags_missing_files(tmp_path):
    result = simulate_build_test(str(tmp_path))
    assert result.success is False
    assert "MISSING: prisma/schema.prisma" in result.error_log
    assert "MISSING: .env.example" in result.error_log


def test_simulate_build_test_passes_for_complete_project(tmp_path):
    _make_complete_project(tmp_path)
    result = simulate_build_test(str(tmp_path))
    assert result.success is True


def test_heal_project_restores_emptied_component(tmp_path):
    _make_complete_project(tmp_path)
    broken_file = _inject_bug(str(tmp_path))
    assert os.path.getsize(broken_file) == 0

    report = heal_project(str(tmp_path))

    assert report["success"] is True
    assert os.path.getsize(broken_file) > 0


def test_heal_project_never_crashes_and_returns_well_formed_report(tmp_path):
    # An empty directory needs more individual patches than MAX_RETRIES
    # allows in one pass — it must still return a structured report rather
    # than raising.
    report = heal_project(str(tmp_path))
    assert "success" in report
    assert "healing_log" in report
    assert report["attempts"] >= 1
