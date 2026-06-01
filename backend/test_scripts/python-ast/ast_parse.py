import ast
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR
while REPO_ROOT != REPO_ROOT.parent and not (REPO_ROOT / 'backend').exists():
    REPO_ROOT = REPO_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.retrieval.parser import ASTParser

DEFAULT_PY_FILE = SCRIPT_DIR / "sample_calc.py"
OUTPUT_DIR = SCRIPT_DIR

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def save_ast_to_file(file_path, output_dir=OUTPUT_DIR):
    try:
        file_path = Path(file_path)
        # Read source code
        with open(file_path, "r", encoding="utf-8") as f:
            source_code = f.read()

        # Parse AST
        tree = ast.parse(source_code)

        # Convert AST to readable string
        ast_dump = ast.dump(tree, indent=4)

        # Save to file
        output_file = output_dir / "ast_output.txt"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(ast_dump)

        print(f"AST saved to '{output_file}'")

        # Parse AST using ASTParser instance
        parser = ASTParser()
        parser_val = parser.parse_file(file_path)

        # Save parsed symbols to JSON
        output_file_2 = output_dir / "ast_output_2.txt"
        with open(output_file_2, "w", encoding="utf-8") as f:
            f.write(json.dumps(parser_val, indent=2))

        print(f"AST saved to '{output_file_2}'")

    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    prompt = f"Enter Python file path [{DEFAULT_PY_FILE}]: "
    file_path = input(prompt).strip() or str(DEFAULT_PY_FILE)
    save_ast_to_file(file_path)

#To run this script: python -m backend.test_scripts.python-ast.ast_parse