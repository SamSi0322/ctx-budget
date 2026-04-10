"""Dependency graph: imports, calls, inheritance.

Builds import relationships between files in the codebase index
and provides graph traversal for finding related code.
"""

import os
from dataclasses import dataclass, field

from ctx_budget.indexer import CodebaseIndex


@dataclass
class DependencyGraph:
    """Import-based dependency graph between files.

    Edges represent import relationships: if file A imports file B,
    there is an edge from A to B.
    """
    edges: dict[str, list[str]] = field(default_factory=dict)
    _reverse: dict[str, list[str]] = field(default_factory=dict)

    def dependents(self, filepath: str) -> list[str]:
        """Files that import this file.

        Parameters
        ----------
        filepath : str
            Relative path of the file.

        Returns
        -------
        list[str]
            List of file paths that import the given file.
        """
        return list(self._reverse.get(filepath, []))

    def dependencies(self, filepath: str) -> list[str]:
        """Files this file imports.

        Parameters
        ----------
        filepath : str
            Relative path of the file.

        Returns
        -------
        list[str]
            List of file paths imported by the given file.
        """
        return list(self.edges.get(filepath, []))

    def related(self, filepath: str, depth: int = 1) -> set[str]:
        """Files within N hops of this file (both directions).

        Parameters
        ----------
        filepath : str
            Relative path of the file.
        depth : int
            Number of hops to follow.

        Returns
        -------
        set[str]
            Set of related file paths (excluding the input file itself).
        """
        visited = set()
        current_level = {filepath}

        for _ in range(depth):
            next_level = set()
            for f in current_level:
                for dep in self.edges.get(f, []):
                    if dep not in visited and dep != filepath:
                        next_level.add(dep)
                for dep in self._reverse.get(f, []):
                    if dep not in visited and dep != filepath:
                        next_level.add(dep)
            visited.update(next_level)
            current_level = next_level
            if not current_level:
                break

        return visited

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {"edges": self.edges}

    @classmethod
    def from_dict(cls, data: dict) -> "DependencyGraph":
        """Deserialize from dictionary."""
        graph = cls(edges=data.get("edges", {}))
        graph._build_reverse()
        return graph

    def _build_reverse(self):
        """Build the reverse edge index."""
        self._reverse = {}
        for src, targets in self.edges.items():
            for tgt in targets:
                if tgt not in self._reverse:
                    self._reverse[tgt] = []
                if src not in self._reverse[tgt]:
                    self._reverse[tgt].append(src)


def _module_to_filepath(module_name: str, file_paths: set[str]) -> str | None:
    """Try to resolve a module name to a file path in the project.

    Parameters
    ----------
    module_name : str
        Dotted module name (e.g., 'models.user').
    file_paths : set[str]
        Set of known file paths in the project.

    Returns
    -------
    str or None
        Matching file path, or None if not found.
    """
    # Convert dots to path separators
    parts = module_name.split(".")

    # Try progressively shorter prefixes
    for i in range(len(parts), 0, -1):
        candidate = "/".join(parts[:i]) + ".py"
        if candidate in file_paths:
            return candidate
        # Also try as package __init__.py
        candidate_init = "/".join(parts[:i]) + "/__init__.py"
        if candidate_init in file_paths:
            return candidate_init

    # Try just the last component
    last = parts[-1] + ".py"
    for fp in file_paths:
        if fp.endswith("/" + last) or fp == last:
            return fp

    return None


def build_dependency_graph(index: CodebaseIndex) -> DependencyGraph:
    """Build a dependency graph from a codebase index.

    Resolves import statements to file paths within the project.

    Parameters
    ----------
    index : CodebaseIndex
        The codebase index to build the graph from.

    Returns
    -------
    DependencyGraph
        The dependency graph.
    """
    file_paths = {fi.path for fi in index.files}
    edges: dict[str, list[str]] = {}

    for file_info in index.files:
        deps = []
        for imp in file_info.imports:
            resolved = _module_to_filepath(imp, file_paths)
            if resolved and resolved != file_info.path and resolved not in deps:
                deps.append(resolved)
        if deps:
            edges[file_info.path] = deps

    graph = DependencyGraph(edges=edges)
    graph._build_reverse()
    return graph
