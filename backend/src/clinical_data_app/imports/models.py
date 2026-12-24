from dataclasses import dataclass, field


@dataclass(frozen=True)
class OriginalCell:
    raw: str | None
    kind: str
    number_format: str = "General"
    formula: str | None = None


@dataclass(frozen=True)
class Issue:
    row: int
    column: str
    header: str
    display_name: str
    group: str
    raw: str | None
    severity: str
    reason: str
    suggestion: str = "请核对模板及单元格内容后重新上传。"


@dataclass(frozen=True)
class ParsedRow:
    number: int
    values: dict[str, str]
    formats: dict[str, str]
    originals: dict[str, OriginalCell]


@dataclass
class ParsedWorkbook:
    rows: list[ParsedRow] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    total: int = 0

    @property
    def error_count(self) -> int:
        return sum(issue.severity == "error" for issue in self.issues)

    @property
    def warning_count(self) -> int:
        return len(self.issues) - self.error_count

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0
