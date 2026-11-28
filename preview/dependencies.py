"""Shared component registry, dependency tracking and cycle detection."""
from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple

from .schema import make_node, validate_node

MAX_COMPONENT_EXPANSION_DEPTH = 6


class DependencyGraph:
    """Tracks screen -> shared component dependencies and reverse dependents."""

    def __init__(self, components: Dict[str, Dict[str, Any]] | None = None, screen_deps: Dict[str, List[str]] | None = None):
        self.components: Dict[str, Dict[str, Any]] = dict(components or {})
        self.screen_deps: Dict[str, List[str]] = {k: list(v) for k, v in (screen_deps or {}).items()}

    def register_component(self, comp_id: str, definition: Dict[str, Any]) -> None:
        self.components[comp_id] = dict(definition)

    def set_screen_dependencies(self, screen_id: str, deps: List[str]) -> None:
        self.screen_deps[screen_id] = sorted(set(deps))

    def reverse_dependents(self, changed_component_ids: Set[str]) -> Set[str]:
        """Return all screen IDs transitively depending on any changed component."""
        affected_comps = set(changed_component_ids)
        changed = True
        while changed:
            changed = False
            for cid, comp in self.components.items():
                if cid in affected_comps:
                    continue
                cdeps = set(comp.get("dependencies") or [])
                if cdeps & affected_comps:
                    affected_comps.add(cid)
                    changed = True

        affected_screens: Set[str] = set()
        for sid, deps in self.screen_deps.items():
            if set(deps) & affected_comps:
                affected_screens.add(sid)
        return affected_screens

    def affected_by_files(self, changed_files: Set[str]) -> Tuple[Set[str], Set[str]]:
        """Return (affected_component_ids, affected_screen_ids) for a set of changed files."""
        changed_comps = {
            cid for cid, comp in self.components.items()
            if comp.get("source") in changed_files
        }
        return changed_comps, self.reverse_dependents(changed_comps)

    def detect_cycles(self) -> List[List[str]]:
        """Detect cycles among shared component definitions."""
        cycles: List[List[str]] = []
        visited: Set[str] = set()

        def dfs(node: str, stack: List[str], in_stack: Set[str]) -> None:
            visited.add(node)
            stack.append(node)
            in_stack.add(node)
            comp = self.components.get(node, {})
            for dep in comp.get("dependencies") or []:
                if dep in in_stack:
                    idx = stack.index(dep)
                    cycles.append(stack[idx:] + [dep])
                elif dep in self.components and dep not in visited:
                    dfs(dep, stack, in_stack)
            stack.pop()
            in_stack.remove(node)

        for cid in sorted(self.components):
            if cid not in visited:
                dfs(cid, [], set())
        return cycles

    def resolve_node_references(
        self,
        node: Dict[str, Any],
        *,
        seen: Set[str] | None = None,
        depth: int = 0,
    ) -> Dict[str, Any]:
        """Safely expand component_ref nodes while breaking cycles and capping recursion."""
        active_seen = set(seen or set())
        out = dict(node)
        if node.get("type") == "component_ref" and node.get("componentRef"):
            cid = node["componentRef"]
            if cid in active_seen:
                return make_node(
                    node.get("id", f"cycle-{cid}"),
                    "unsupported",
                    properties={
                        "originalComponent": cid,
                        "reason": f"Circular component reference detected ({cid})",
                    },
                    source=node.get("source"),
                    confidence="low",
                )
            if depth >= MAX_COMPONENT_EXPANSION_DEPTH:
                return make_node(
                    node.get("id", f"depth-{cid}"),
                    "unsupported",
                    properties={
                        "originalComponent": cid,
                        "reason": f"Component expansion depth limit reached ({cid})",
                    },
                    source=node.get("source"),
                    confidence="low",
                )
            comp = self.components.get(cid)
            if comp and isinstance(comp.get("layout"), dict):
                next_seen = active_seen | {cid}
                expanded = self.resolve_node_references(comp["layout"], seen=next_seen, depth=depth + 1)
                # Preserve wrapper id/properties and merge passed textRef if component has none
                merged = dict(expanded)
                merged["id"] = node.get("id") or expanded.get("id") or cid
                merged["componentRef"] = cid
                if node.get("textRef") and not merged.get("textRef"):
                    merged["textRef"] = node["textRef"]
                if node.get("properties"):
                    merged_props = dict(merged.get("properties") or {})
                    merged_props.update(node["properties"])
                    merged["properties"] = merged_props
                # Preserve any trailing-closure / slot children passed to the component call site
                passed_children = node.get("children")
                if isinstance(passed_children, list) and passed_children:
                    resolved_passed = [
                        self.resolve_node_references(c, seen=next_seen, depth=depth + 1)
                        for c in passed_children
                        if isinstance(c, dict)
                    ]
                    if merged.get("type") in ("vstack", "hstack", "zstack", "section", "card", "scroll", "list", "form", "navigation"):
                        merged["children"] = list(merged.get("children") or []) + resolved_passed
                    else:
                        merged = make_node(
                            merged["id"],
                            "vstack",
                            properties={"spacing": 12},
                            children=[merged] + resolved_passed,
                            source=node.get("source"),
                            confidence=merged.get("confidence", "high"),
                        )
                validated = validate_node(merged)
                return validated if validated is not None else merged
        if isinstance(node.get("children"), list):
            out["children"] = [
                self.resolve_node_references(c, seen=active_seen, depth=depth)
                for c in node["children"]
                if isinstance(c, dict)
            ]
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {
            "components": self.components,
            "screenDependencies": self.screen_deps,
            "cycles": self.detect_cycles(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DependencyGraph":
        return cls(
            components=data.get("components") or {},
            screen_deps=data.get("screenDependencies") or {},
        )
