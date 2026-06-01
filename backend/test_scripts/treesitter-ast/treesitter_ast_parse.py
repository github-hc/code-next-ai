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

from backend.retrieval.parser import TreeSitterParser

DEFAULT_TS_FILE = SCRIPT_DIR / "sample-react-fe.tsx"
OUTPUT_FILE = SCRIPT_DIR / "treesitter_ast_output.json"

def save_ast_to_file(file_path, output_file=OUTPUT_FILE):
    try:
        # Parse AST using TreeSitterParser instance
        parser = TreeSitterParser()
        parser_val = parser.parse_file(file_path)

        # Save parsed symbols to JSON
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(json.dumps(parser_val, indent=2))

        print(f"AST saved to '{output_file}'")

    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    prompt = f"Enter TypeScript/TSX file path [{DEFAULT_TS_FILE}]: "
    file_path = input(prompt).strip() or str(DEFAULT_TS_FILE)
    save_ast_to_file(file_path)

#To run this script: python -m backend.test_scripts.treesitter-ast.treesitter_ast_parse
