"""Package dependency resolver."""

from __future__ import annotations


class ResolutionError(Exception):
    pass


class ConflictError(ResolutionError):
    pass


class CycleError(ResolutionError):
    pass


def resolve(
    packages: dict[str, dict[str, dict[str, str]]],
    roots: dict[str, str],
) -> list[tuple[str, str]]:
    selected: dict[str, str] = {}
    order: list[tuple[str, str]] = []
    visited: set[str] = set()

    def dfs(name: str, version: str) -> None:
        if name not in packages or version not in packages[name]:
            raise ResolutionError(f"Unknown package {name}=={version}")
        selected[name] = version
        for dep, dep_ver in packages[name][version].items():
            if dep not in visited:
                dfs(dep, dep_ver)
        visited.add(name)
        order.append((name, version))

    for root_name, root_ver in roots.items():
        if root_name not in visited:
            dfs(root_name, root_ver)

    return order
