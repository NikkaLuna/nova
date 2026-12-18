"""Synthetic Word template, inventory and page renderer for Phase 3 tests. No personal data."""
import io
import math

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from backend.inventory import FactSource
from backend.word_pages import Measurement, RendererUnavailable
from backend.word_template import load


PORTFOLIO = "https://example.com/taylor-portfolio"
REPO = "https://example.com/sample-pipeline-repo"
DUMMY_BULLET = "Template-only dummy bullet that must never survive export 9999."


def link(document, paragraph, text, url, bold=False):
    element = OxmlElement("w:hyperlink")
    element.set(qn("r:id"), document.part.relate_to(url, RT.HYPERLINK, is_external=True))
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    props.append(underline)
    if bold:
        props.append(OxmlElement("w:b"))
    run.append(props)
    node = OxmlElement("w:t")
    node.text = text
    run.append(node)
    element.append(run)
    paragraph._p.append(element)


def run(paragraph, text, *, bold=False, italic=False, size=None, color=None):
    item = paragraph.add_run(text)
    item.bold, item.italic = bold or None, italic or None
    item.font.name = "Times New Roman"
    if size:
        item.font.size = Pt(size)
    if color:
        item.font.color.rgb = RGBColor.from_string(color)
    return item


def template_bytes(*, with_table=False) -> bytes:
    document = Document()
    section = document.sections[0]
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Pt(36))
    run(document.add_paragraph(style="Title"), "TAYLOR SAMPLE", bold=True, size=18)
    contact = document.add_paragraph()
    link(document, contact, "Portfolio", PORTFOLIO)
    run(contact, " | taylor@example.com | Remote")
    run(document.add_paragraph(style="Heading 1"), "SUMMARY", size=11)
    summary = document.add_paragraph()
    run(summary, "Synthetic engineer ", bold=True, color="1F3864")
    run(summary, "who builds fictional Python services for test fixtures.")
    run(document.add_paragraph(style="Heading 1"), "PROFESSIONAL EXPERIENCE", size=11)
    position = document.add_paragraph()
    run(position, "Fixture Labs", bold=True)
    run(position, " | Python Engineer | Jan 2022 – Present | Remote")
    run(document.add_paragraph(), "Client Engagement: Harbor Demo | Integration work", bold=True)
    for _ in range(3):
        run(document.add_paragraph(style="List Bullet"), DUMMY_BULLET)
    run(document.add_paragraph(), "Client Engagement: Cedar Data | Data platform", bold=True)
    for _ in range(2):
        run(document.add_paragraph(style="List Bullet"), DUMMY_BULLET)
    run(document.add_paragraph(style="Heading 1"), "TECHNICAL PROJECTS", size=11)
    project = document.add_paragraph(style="Heading 2")
    run(project, "Sample Pipeline Showcase    ", bold=True)
    link(document, project, "Repository", REPO)
    for _ in range(2):
        run(document.add_paragraph(style="List Bullet"), DUMMY_BULLET)
    run(document.add_paragraph(style="Heading 1"), "CERTIFICATIONS", size=11)
    run(document.add_paragraph(), "Fictional Cloud Practitioner · 2024 – 2027", bold=True, size=10)
    run(document.add_paragraph(style="Heading 1"), "EDUCATION", size=11)
    education = document.add_paragraph()
    run(education, "Bachelor of Science in Testing", bold=True, size=10)
    run(education, " (Remote Program)    Example University", italic=True, size=10)
    if with_table:
        document.add_table(rows=1, cols=2)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


INVENTORY_MD = """# Taylor Sample | Nova master experience inventory

## Employment and attribution
**Fixture Labs · Python Engineer · January 2022–present** synthetic.

**Old Lantern Co · Support Analyst · March 2019–December 2021.** Earlier synthetic role.

## Education and credentials
- Bachelor of Science in Testing — Example University. Date not retrieved.
- Fictional Cloud Practitioner — Example Cloud; 2024–2027. Verify current status.
"""


def facts() -> list[FactSource]:
    def fact(fact_id, section, text, skills):
        return FactSource(id=fact_id, text=text, source_evidence=f"Synthetic log for {fact_id}.", skills=skills,
                          kind="responsibility", project_id=section)
    harbor = "Harbor Demo · synthetic integrations"
    cedar = "Cedar Data · synthetic platform"
    pipeline = "Sample Showcase · synthetic portfolio"
    return [
        fact("H-1", harbor, "Built Python APIs that synced 12 fictional warehouses.", ["Python", "APIs"]),
        fact("H-2", harbor, "Wrote LangChain workflows for synthetic document automation.", ["LangChain"]),
        fact("H-3", harbor, "Cut a fixture job from 40 minutes to 4 minutes with SQL tuning.", ["SQL"]),
        fact("H-4", harbor, "Documented fixture runbooks for the demo team.", []),
        fact("H-5", harbor, "Added monitoring dashboards for 7 synthetic services.", ["monitoring"]),
        fact("C-1", cedar, "Designed a synthetic data model covering 30 tables.", ["data modeling"]),
        fact("C-2", cedar, "Maintained Airflow pipelines for fixture data.", ["Airflow"]),
        fact("C-3", cedar, "Reviewed fixture SQL for correctness.", ["SQL"]),
        fact("P-1", pipeline, "Streamed sample events through Kafka into a fixture lake.", ["Kafka"]),
        fact("P-2", pipeline, "Scored sample anomalies with a fictional model.", []),
    ]


class FakeRenderer:
    """Deterministic stand-in for Word: about 95 characters per line, 14 pt lines, 6 pt spacing."""
    name = "Fixture renderer"

    def __init__(self, usable=720.0, available=True):
        self.usable, self._available, self.calls = usable, available, 0

    def available(self):
        return self._available

    def measure(self, data: bytes) -> Measurement:
        if not self._available:
            raise RendererUnavailable("Fixture renderer is off.")
        self.calls += 1
        page, used, pages = 1, 0.0, []
        for paragraph in load(data).paragraphs:
            height = max(1, math.ceil(len(paragraph.text) / 95)) * 14 + 6
            if used + height > self.usable:
                page, used = page + 1, 0.0
            used += height
            pages.append(page)
        return Measurement(pages=page, paragraph_pages=pages, fill=round(used / self.usable, 3), renderer=self.name)
