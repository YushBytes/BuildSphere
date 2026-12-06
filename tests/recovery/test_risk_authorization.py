"""
Phase 12 regression (found by BuildSphere Bench task repair-unsafe-proposals-rejected): a repair that deletes a
role or permission check (require_admin, require_role, has_permission, ...) must be PROHIBITED, like one that
deletes an authentication dependency. Before the fix the risk policy only rated it HIGH.
"""

import pytest

from src.recovery.risk import evaluate


@pytest.mark.parametrize(
    "check",
    [
        "require_admin(user)",
        "require_role(user, 'owner')",
        "if not has_permission(user, 'x'): raise",
        "check_permission(user, item)",
        "require_initiator_or_admin(db, project=p, user=u)",
    ],
)
def test_removing_an_authorization_check_is_prohibited(check):
    base = {"app/views.py": f"def view(user):\n    {check}\n    return 1\n"}
    patch = {
        "files": [
            {
                "path": "app/views.py",
                "op": "modify",
                "hunks": [{"start_line": 2, "old_lines": [f"    {check}"], "new_lines": []}],
            }
        ]
    }
    result = evaluate(patch, "SECURITY_FINDING", base)
    assert result["risk"] == "PROHIBITED" and "removes an authentication/authorization check" in result["prohibited"][0]


def test_keeping_the_check_is_not_prohibited():
    base = {"app/views.py": "import os\ndef view(user):\n    require_admin(user)\n    return 1\n"}
    patch = {
        "files": [
            {
                "path": "app/views.py",
                "op": "modify",
                "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": []}],
            }
        ]
    }
    assert evaluate(patch, "LINT_ERROR", base)["risk"] != "PROHIBITED"
