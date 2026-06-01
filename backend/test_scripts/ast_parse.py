import ast
import json
from backend.retrieval.parser import ASTParser

def save_ast_to_file(file_path, output_file="ast_output.txt"):
    try:
        # Read source code
        with open(file_path, "r", encoding="utf-8") as f:
            source_code = f.read()

        # Parse AST
        tree = ast.parse(source_code)

        # Convert AST to readable string
        ast_dump = ast.dump(tree, indent=4)

        # Save to file
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(ast_dump)

        print(f"AST saved to '{output_file}'")

        # Parse AST using ASTParser instance
        parser = ASTParser()
        parser_val = parser.parse_file(file_path)

        # Save parsed symbols to JSON
        with open('ast_output_2.txt', "w", encoding="utf-8") as f:
            f.write(json.dumps(parser_val, indent=2))

        print(f"AST saved to 'ast_output_2.txt'")

    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    file_path = input("Enter Python file path: ").strip()
    save_ast_to_file(file_path)