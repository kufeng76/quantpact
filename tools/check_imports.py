"""Static package graph, including imports inside functions."""

import ast
import json
from pathlib import Path


def measure(root: Path) -> dict:
    files = {
        ".".join(p.relative_to(root).with_suffix("").parts).removesuffix(".__init__"): p
        for p in root.rglob("*.py")
    }
    graph = {m: set() for m in files}
    for module, path in files.items():
        for stmt in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(stmt, ast.ImportFrom):
                base = ["quantpact", *module.split(".")]
                if stmt.level:
                    count = len(base) - stmt.level + int(path.stem == "__init__")
                    base = base[:count]
                else:
                    base = []
                prefix = ".".join(base + ([stmt.module] if stmt.module else []))
                names = [prefix + "." + a.name for a in stmt.names]
            elif isinstance(stmt, ast.Import):
                names = [a.name for a in stmt.names]
            else:
                continue
            for name in names:
                if not name.startswith("quantpact."):
                    continue
                target = name.removeprefix("quantpact.")
                if target not in files:
                    target = target.rpartition(".")[0]
                if target in files and target != module:
                    graph[module].add(target)
    reach = {m: set(n) for m, n in graph.items()}
    for through in reach:
        for m in reach:
            if through in reach[m]:
                reach[m].update(reach[through])
    components = {
        tuple(sorted(n for n in reach[m] if m in reach[n])) for m in graph if m in reach[m]
    }
    pairs = sorted((m, n) for m in graph for n in graph[m] if m < n and m in graph[n])
    return dict(
        modules=len(files),
        groups=[list(g) for g in sorted(components)],
        mutual_pairs=pairs,
        edges={m: sorted(n) for m, n in graph.items()},
    )


if __name__ == "__main__":
    print(json.dumps(measure(Path("src/quantpact")), indent=2))
