import os
from pathlib import Path
from typing import Dict, List, Optional

from src.security import UnsafePathError, contained_path, ensure_within


def _write_contained(project_root: Path, target: Path, content: str) -> None:
    """
    Creates parent directories, then re-verifies containment before writing:
    a directory that became a symlink between validation and mkdir, or a
    pre-existing symlink at the target itself, is refused instead of being
    written through.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    ensure_within(project_root, target.parent)
    if target.is_symlink():
        raise UnsafePathError(f"Refusing to write through a symlink: {target.name!r}")
    with open(target, "w", encoding="utf-8") as f:
        f.write(content)


def write_project(output_dir: str, files: Dict[str, str], *, workspace_root: Optional[Path] = None) -> List[str]:
    """
    Writes `{relative_path: content}` under `output_dir` and returns the
    written absolute paths.

    Every relative path is validated and resolved with `contained_path()`
    BEFORE anything is written, so an unsafe manifest writes nothing at all
    (no partial project). If `workspace_root` is given, `output_dir` itself
    must also be inside it. Raises UnsafePathError on any violation.
    """
    project_root = Path(output_dir)
    if workspace_root is not None:
        ensure_within(workspace_root, project_root)
    project_root.mkdir(parents=True, exist_ok=True)
    project_root = project_root.resolve()

    targets = [(contained_path(project_root, rel), content) for rel, content in files.items()]

    written = []
    for target, content in targets:
        _write_contained(project_root, target, content)
        written.append(str(target))
    return written


def print_file_tree(output_dir: str):
    """
    Prints a tree view of all generated files.
    """
    print(f"\n  Generated file tree: {output_dir}")
    for root, dirs, files in os.walk(output_dir):
        # Skip node_modules and hidden folders
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'node_modules']
        level   = root.replace(output_dir, '').count(os.sep)
        indent  = '  ' + '    ' * level
        folder  = os.path.basename(root)
        print(f"{indent}📁 {folder}/")
        sub     = '  ' + '    ' * (level + 1)
        for file in files:
            print(f"{sub}📄 {file}")
