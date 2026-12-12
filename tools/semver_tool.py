# 📄 Dosya Yolu: /nova9/tools/semver_tool.py
# 📌 Amac: Plugin version ve dependency constraint karsilastirmalarini yapmak
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Major.Minor.Patch formatini ve temel comparison operatorlerini dis arac olarak saglar.

# Bagimli Oldugu Katman: Tool

import re
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Semver:
    major: int
    minor: int
    patch: int


class SemverTool:
    VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
    OPERATORS = (">=", "<=", "==", ">", "<")
    WILDCARD = "*"

    def parse(self, value: str) -> Semver:
        match = self.VERSION_PATTERN.fullmatch(value)
        if match is None:
            raise ValueError("INVALID_SEMVER")
        return Semver(
            major=int(match.group(1)),
            minor=int(match.group(2)),
            patch=int(match.group(3)),
        )

    def satisfies(self, version: str, constraint: str) -> bool:
        parsed = self.parse(version)
        normalized = constraint.strip()
        if normalized == self.WILDCARD:
            return True

        clauses = [item.strip() for item in normalized.split(",") if item.strip()]
        if not clauses:
            raise ValueError("INVALID_SEMVER_CONSTRAINT")

        return all(self._matches(parsed, clause) for clause in clauses)

    def is_greater(self, candidate: str, current: str) -> bool:
        return self.parse(candidate) > self.parse(current)

    def _matches(self, version: Semver, clause: str) -> bool:
        operator = next(
            (item for item in self.OPERATORS if clause.startswith(item)),
            None,
        )
        if operator is None:
            operator = "=="
            target_text = clause
        else:
            target_text = clause[len(operator):].strip()

        target = self.parse(target_text)

        if operator == "==":
            return version == target
        if operator == ">=":
            return version >= target
        if operator == "<=":
            return version <= target
        if operator == ">":
            return version > target
        if operator == "<":
            return version < target
        raise ValueError("INVALID_SEMVER_CONSTRAINT")
