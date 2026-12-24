"""Pure advisory check for a trusted host. Never takes action or authenticates inputs."""
import re

CHECKS = frozenset({"sender", "receiver"} | {
    f"verify ({os}, {version})" for os in ("ubuntu-latest", "windows-latest")
    for version in ("3.11", "3.14")
})
PROTECTED = {
    "agents.md", "claude.md", "codeowners", "constitution.md", "roadmap.md",
    "security.md", "contributing.md", "integration.md", "agent_merge.py",
    "test_agent_merge.py", ".gitmodules", ".gitattributes",
}


def eligible(*, repository, base, head, reviews, checks, paths, current, resolved,
             paused, authorized, independent, complete):
    """Only allow supervised development PRs with exact, fresh host attestations."""
    if repository != "dennie-seth/zeroth-factory" or base != "dev":
        return False
    if paused is not False or any(v is not True for v in
                                  (current, resolved, authorized, independent, complete)):
        return False
    if type(head) is not str or not re.fullmatch("[0-9a-f]{40}", head):
        return False
    if reviews != {"codex": head, "claude": head}:
        return False
    if checks != {name: (head, "success") for name in CHECKS}:
        return False
    if type(paths) is not list or not paths:
        return False
    for path in paths:
        if type(path) is not str or not path.isprintable() or "\\" in path:
            return False
        parts = path.casefold().split("/")
        if any(not p or p.startswith(".") or p.endswith((" ", ".")) or
               p in PROTECTED or p == "ci" for p in parts):
            return False
    return True
