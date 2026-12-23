def golden_mutants_v1() -> dict[str, str]:
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).parent / "golden.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "MUTANTS")
    return ast.literal_eval(node.value)
