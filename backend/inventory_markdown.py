import re

from pydantic import BaseModel, ConfigDict, Field

from .evidence import find_topics
from .inventory import FactSource, InventoryImport


RECORD = re.compile(r"^###\s+([A-Z]+-\d+)\s+·\s+(.+)$")
SECTION = re.compile(r"^##\s+(.+)$")
SUPPORTED_KINDS = {"implemented", "validated", "portfolio"}


class MarkdownInventory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markdown: str = Field(min_length=1, max_length=2_000_000)


def parse_markdown_inventory(document: MarkdownInventory) -> InventoryImport:
    text = document.markdown.lstrip("\ufeff")
    if not re.search(r"(?im)^#\s+[^\n]*\bnova master experience inventory\s*$", text):
        raise ValueError("Choose a Nova master experience inventory Markdown file.")
    section = ""
    records = []
    for block in re.split(r"(?m)(?=^#{1,3}\s)", text):
        lines = block.splitlines()
        if not lines:
            continue
        heading, *body = lines
        section_match = SECTION.fullmatch(heading)
        if section_match:
            section = section_match[1].strip()
            continue
        record = RECORD.fullmatch(heading)
        if not record:
            continue
        record_id, title = record.groups()
        content = [line.strip() for line in body if line.strip()]
        if len(content) < 2:
            raise ValueError(f"Inventory entry {record_id} is missing its status or claim.")
        metadata = content[0].split(" · ", 2)
        if len(metadata) != 3:
            raise ValueError(f"Inventory entry {record_id} is missing source metadata.")
        kind, review_state, source_refs = metadata
        claim = content[1]
        scope = next((line.removeprefix("*Scope.*").strip()
                      for line in content[2:] if line.startswith("*Scope.*")), None)
        withheld = review_state.casefold() in {"held", "excluded", "rejected"} or any(
            "withhold from export." in line.casefold() for line in content
        )
        eligible = (not withheld and kind.casefold() in SUPPORTED_KINDS and
                    review_state.casefold() in {"pending review", "approved"})
        records.append(FactSource(
            id=record_id, text=claim, source_evidence=block.strip(),
            skills=find_topics(claim, set()), kind="responsibility", project_id=section or None,
            measurement_scope=scope, approval_state="pending" if eligible else "rejected",
            original_title=title, original_kind=kind, original_review_state=review_state,
            source_references=source_refs, withheld_from_matching=not eligible,
        ))
    if not records:
        raise ValueError("No inventory entries with record IDs were found in this Markdown file.")
    return InventoryImport(schema_version="2.1", facts=records)
