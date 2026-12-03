from dataclasses import dataclass, field


@dataclass
class Book:
    isbn: str
    title: str
    authors: list[str | None] = field(default_factory=list)
    genres: list[str] | None = field(default_factory=list)
    publish_date: str | None = None
    work_id: str | None = None
    cover_url: str | None = None
    literary_form: str | None = None
