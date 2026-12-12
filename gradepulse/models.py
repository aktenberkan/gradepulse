from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Grade:
    course_id: str
    course_name: str
    assessment_id: str
    assessment_name: str
    value: str | None

    @property
    def key(self):
        return self.course_id, self.assessment_id


class Provider(Protocol):
    def fetch(self) -> list[Grade]: ...


class SnapshotError(ValueError):
    pass


def validate(rows: list[Grade]) -> None:
    if not rows:
        raise SnapshotError("Empty snapshot")
    seen = set()
    for row in rows:
        fields = (row.course_id, row.course_name, row.assessment_id, row.assessment_name)
        if any(not isinstance(v, str) or not v.strip() or len(v) > 160 for v in fields):
            raise SnapshotError("Invalid identifiers or labels")
        if row.key in seen:
            raise SnapshotError("Duplicate assessment identity")
        if row.value is not None and (not isinstance(row.value, str) or not row.value.strip() or len(row.value) > 80):
            raise SnapshotError("Invalid grade value")
        seen.add(row.key)
