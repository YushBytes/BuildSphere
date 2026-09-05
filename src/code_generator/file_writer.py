import os


def write_file(path: str, content: str) -> str:
    """
    Writes content to a file.
    Creates all parent directories if they don't exist.
    Returns the full path of the written file.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def write_project(output_dir: str, files: dict) -> list:
    """
    Takes a dict of { relative_path: content }
    Writes every file to disk under output_dir.
    Returns list of written file paths.
    """
    written = []
    for relative_path, content in files.items():
        full_path = os.path.join(output_dir, relative_path)
        write_file(full_path, content)
        written.append(full_path)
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