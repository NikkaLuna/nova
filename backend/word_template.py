"""Word template analysis, formatting-preserving rendering and export checks.

The master template is formatting only. Nova never edits it: rendering always starts from a copy of
its bytes, reuses its paragraphs as prototypes and replaces every content slot with approved values.
"""
import io
import re
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Literal

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pydantic import BaseModel

from .evidence import normalize


Role = Literal["name", "contact", "heading", "summary", "skills", "position", "engagement", "bullet",
               "project", "certification", "education", "spacer", "other"]
Section = Literal["header", "summary", "skills", "experience", "projects", "certifications", "education", "other"]
BODY_SECTIONS = ("experience", "projects", "certifications", "education")
DATE_RANGE = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}\b|\b(?:19|20)\d{2}\s*[-–—]", re.I)
PLACEHOLDER = re.compile(r"\b(?:TBD|TODO|XXX|lorem ipsum)\b|\{\{|\[\s*(?:insert|add|placeholder)", re.I)
SKILLS_LABEL = "TECHNICAL SKILLS"
SEPARATOR = " · "


class Slot(BaseModel):
    index: int
    role: Role
    section: Section
    text: str
    numbered: bool


class TemplateStructure(BaseModel):
    slots: list[Slot]
    problems: list[str]
    warnings: list[str]


def section_for(text: str) -> Section:
    upper = text.upper()
    if any(word in upper for word in ("SUMMARY", "OBJECTIVE", "PROFILE")):
        return "summary"
    if "SKILL" in upper:
        return "skills"
    if "EXPERIENCE" in upper or "EMPLOYMENT" in upper:
        return "experience"
    if "PROJECT" in upper:
        return "projects"
    if "CERTIFICATION" in upper or "CREDENTIAL" in upper or "LICENSE" in upper:
        return "certifications"
    if "EDUCATION" in upper:
        return "education"
    return "other"


def numbered(paragraph) -> bool:
    ppr = paragraph._p.pPr
    if ppr is not None and ppr.numPr is not None:
        return True
    style = paragraph.style
    while style is not None:
        style_ppr = style.element.pPr
        if style_ppr is not None and style_ppr.numPr is not None:
            return True
        style = style.base_style
    return False


def heading(paragraph, text: str) -> bool:
    name = (paragraph.style.name or "").lower()
    if name.startswith("heading 1"):
        return bool(text)
    return bool(text) and text.isupper() and len(text) <= 40 and section_for(text) != "other" \
        and not text.startswith(SKILLS_LABEL) and any(run.bold for run in paragraph.runs)


def load(data: bytes):
    return Document(io.BytesIO(data))


def analyze(data: bytes) -> TemplateStructure:
    document = load(data)
    slots, problems, warnings = [], [], []
    section: Section = "header"
    for index, paragraph in enumerate(document.paragraphs):
        text = normalize(paragraph.text)
        is_numbered = numbered(paragraph)
        role: Role
        if not text:
            role = "spacer"
        elif not any(slot.role == "name" for slot in slots) and section == "header":
            role = "name"
        elif section == "header" and not any(slot.role == "contact" for slot in slots) and not heading(paragraph, text):
            role = "contact"
        elif heading(paragraph, text):
            role, section = "heading", section_for(text)
        elif text.upper().startswith(SKILLS_LABEL):
            role = "skills"
        elif section == "summary":
            role = "summary"
        elif section == "skills":
            role = "skills"
        elif section == "experience":
            if is_numbered:
                role = "bullet"
            elif DATE_RANGE.search(text) or not any(slot.role == "position" for slot in slots):
                role = "position"
            else:
                role = "engagement"
        elif section == "projects":
            role = "bullet" if is_numbered else "project"
        elif section == "certifications":
            role = "certification"
        elif section == "education":
            role = "education"
        else:
            role = "other"
        slots.append(Slot(index=index, role=role, section=section, text=text, numbered=is_numbered))

    roles = {slot.role for slot in slots}
    for required, label in (("name", "name line"), ("contact", "contact line"), ("summary", "summary paragraph"),
                            ("position", "position heading"), ("bullet", "bulleted accomplishment")):
        if required not in roles:
            problems.append(f"Nova could not find a {label} in this template.")
    if not any(slot.role == "heading" and slot.section == "experience" for slot in slots):
        problems.append("Nova could not find a Professional Experience heading.")
    if document.tables:
        problems.append("The template uses tables. Nova supports single-column templates without layout tables.")
    if len(document.sections) != 1:
        warnings.append("The template has more than one section. Only the first section's layout is checked.")
    body = document.element.body
    if body.findall(".//" + qn("w:txbxContent")):
        warnings.append("The template contains text boxes. Applicant tracking systems may skip their text.")
    if body.findall(".//" + qn("w:drawing")):
        warnings.append("The template contains images or shapes. Applicant tracking systems ignore them.")
    for part_name, parts in (("header", [s.header for s in document.sections]), ("footer", [s.footer for s in document.sections])):
        if any(normalize(p.text) for part in parts for p in part.paragraphs):
            warnings.append(f"The template has text in the page {part_name}. Some applicant tracking systems skip it.")
    return TemplateStructure(slots=slots, problems=problems, warnings=warnings)


def contact_segments(data: bytes, index: int) -> list[dict]:
    """Visible contact segments and their link targets, split on the ' | ' separators."""
    paragraph = load(data).paragraphs[index]
    segments, current, url = [], "", None
    for item in paragraph.iter_inner_content():
        text = item.text
        address = getattr(item, "address", None)
        if address:
            url = address
        for piece in re.split(r"(\|)", text):
            if piece == "|":
                if normalize(current):
                    segments.append({"text": normalize(current), "url": url})
                current, url = "", None
            else:
                current += piece
        if address:
            url = address
    if normalize(current):
        segments.append({"text": normalize(current), "url": url})
    return segments


def paragraph_links(data: bytes, index: int) -> list[dict]:
    paragraph = load(data).paragraphs[index]
    return [{"text": normalize(link.text), "url": link.address} for link in paragraph.hyperlinks if link.address]


@dataclass
class Block:
    role: str
    text: str
    origin: int | None = None          # Template paragraph to copy unchanged when the approved text matches it.
    prototype: int | None = None       # Template paragraph whose formatting a changed or new line reuses.
    lead_in: str = ""
    links: list[dict] = field(default_factory=list)       # [{"text", "url"}] shown after the line text.
    segments: list[dict] = field(default_factory=list)    # Contact line segments [{"text", "url"}].


@dataclass
class ResumePlan:
    name: Block
    contact: Block
    summary: Block
    skills: list[str]
    sections: dict[str, list[Block]]


@dataclass
class Rendered:
    data: bytes
    roles: list[str]
    simplified: list[str]


def visible_text(block: Block) -> str:
    if block.segments:
        return normalize(" | ".join(segment["text"] for segment in block.segments))
    parts = [block.lead_in, block.text, *(item["text"] for item in block.links)]
    return normalize(" ".join(part for part in parts if part))


def bold(rpr) -> bool:
    if rpr is None:
        return False
    element = rpr.find(qn("w:b"))
    return element is not None and element.get(qn("w:val")) not in {"0", "false"}


def text_runs(element):
    return [run for run in element.iter(qn("w:r")) if "".join(t.text or "" for t in run.iter(qn("w:t"))).strip()]


def run_styles(element):
    runs = text_runs(element) or list(element.iter(qn("w:r")))
    lead = runs[0].find(qn("w:rPr")) if runs and bold(runs[0].find(qn("w:rPr"))) else None
    body = next((run.find(qn("w:rPr")) for run in runs if not bold(run.find(qn("w:rPr")))), None)
    if body is None and runs:
        body = runs[0].find(qn("w:rPr"))
    link_runs = [run for link in element.iter(qn("w:hyperlink")) for run in link.iter(qn("w:r"))]
    link = link_runs[0].find(qn("w:rPr")) if link_runs else body
    return lead, body, link


def clear(element):
    for child in list(element):
        if child.tag != qn("w:pPr"):
            element.remove(child)


def add_run(parent, rpr, text: str, *, make_bold: bool | None = None):
    run = OxmlElement("w:r")
    if rpr is not None:
        run.append(deepcopy(rpr))
    if make_bold is not None:
        props = run.find(qn("w:rPr"))
        if props is None:
            props = OxmlElement("w:rPr")
            run.insert(0, props)
        for existing in props.findall(qn("w:b")) + props.findall(qn("w:bCs")):
            props.remove(existing)
        if make_bold:
            props.append(OxmlElement("w:b"))
    for index, piece in enumerate(text.split("\n")):
        if index:
            run.append(OxmlElement("w:br"))
        node = OxmlElement("w:t")
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        node.text = piece
        run.append(node)
    parent.append(run)
    return run


def add_link(document, parent, rpr, text: str, url: str):
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), document.part.relate_to(url, RT.HYPERLINK, is_external=True))
    add_run(link, rpr, text)
    parent.append(link)


def fill(document, element, block: Block):
    lead, body, link = run_styles(element)
    clear(element)
    if block.segments:
        for index, segment in enumerate(block.segments):
            if index:
                add_run(element, body, " | ")
            if segment.get("url"):
                add_link(document, element, link, segment["text"], segment["url"])
            else:
                add_run(element, body, segment["text"])
        return
    if block.lead_in:
        add_run(element, lead if lead is not None else body, block.lead_in + " ", make_bold=True)
        add_run(element, body, block.text, make_bold=False if lead is not None else None)
    else:
        add_run(element, lead if block.role in {"position", "engagement", "project"} and lead is not None else body,
                block.text)
    for item in block.links:
        add_run(element, body, "    ")
        add_link(document, element, link, item["text"], item["url"])


def skills_paragraph(document, prototype, summary, skills: list[str]):
    if prototype is not None:
        element = deepcopy(prototype)
        lead, body, _ = run_styles(element)
        clear(element)
    else:
        # WORD_TEMPLATE.md: Normal paragraph, Times New Roman, 12 pt before, 6 pt after, exactly 14 pt.
        element = OxmlElement("w:p")
        ppr = OxmlElement("w:pPr")
        spacing = OxmlElement("w:spacing")
        for key, value in (("w:before", "240"), ("w:after", "120"), ("w:line", "280"), ("w:lineRule", "exact")):
            spacing.set(qn(key), value)
        ppr.append(spacing)
        element.append(ppr)
        _, body, _ = run_styles(summary)
        body = deepcopy(body) if body is not None else OxmlElement("w:rPr")
        fonts = body.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            body.insert(0, fonts)
        for key in ("w:ascii", "w:hAnsi", "w:cs"):
            fonts.set(qn(key), "Times New Roman")
        lead = None
    add_run(element, lead if lead is not None else body, SKILLS_LABEL + "\n", make_bold=True)
    add_run(element, body, SEPARATOR.join(skills), make_bold=False)
    return element


def render_resume(data: bytes, structure: TemplateStructure, plan: ResumePlan) -> Rendered:
    document = load(data)
    originals = [deepcopy(paragraph._p) for paragraph in document.paragraphs]
    slots = structure.slots
    output, roles, simplified = [], [], []

    def emit(block: Block):
        if block.origin is not None and normalize(slots[block.origin].text) == visible_text(block):
            # Unchanged approved line: keep the template paragraph byte for byte, including mixed runs and links.
            output.append(deepcopy(originals[block.origin]))
        else:
            source = block.prototype if block.prototype is not None else block.origin
            element = deepcopy(originals[source])
            fill(document, element, block)
            output.append(element)
            if block.role in {"name", "contact", "position", "engagement", "project", "certification", "education"}:
                simplified.append(block.text or " | ".join(s["text"] for s in block.segments))
        roles.append(block.role)

    section_slots = {name: [slot for slot in slots if slot.section == name and slot.role != "heading"]
                     for name in BODY_SECTIONS}
    started = set()
    summary_done = skills_done = False
    skills_slot = next((slot for slot in slots if slot.role == "skills"), None)
    for slot in slots:
        if slot.role == "heading":
            output.append(deepcopy(originals[slot.index]))
            roles.append("heading")
            continue
        if slot.section in BODY_SECTIONS:
            if slot.section in started:
                continue
            started.add(slot.section)
            members = section_slots[slot.section]
            content = [member for member in members if member.role != "spacer"]
            first = content[0].index if content else None
            last = content[-1].index if content else None
            leading = [member for member in members if first is None or member.index < first]
            trailing = [member for member in members if last is not None and member.index > last]
            for member in leading:
                output.append(deepcopy(originals[member.index]))
                roles.append("spacer")
            for block in plan.sections.get(slot.section, []):
                emit(block)
            for member in trailing:
                output.append(deepcopy(originals[member.index]))
                roles.append("spacer")
            continue
        if slot.role == "name":
            emit(plan.name)
        elif slot.role == "contact":
            emit(plan.contact)
        elif slot.role == "summary":
            if summary_done:
                continue
            summary_done = True
            emit(plan.summary)
            if skills_slot is None and plan.skills:
                output.append(skills_paragraph(document, None, originals[slot.index], plan.skills))
                roles.append("skills")
                skills_done = True
        elif slot.role == "skills":
            if skills_done:
                continue
            skills_done = True
            if plan.skills:
                output.append(skills_paragraph(document, originals[slot.index], None, plan.skills))
                roles.append("skills")
        else:
            output.append(deepcopy(originals[slot.index]))
            roles.append(slot.role)

    body = document.element.body
    for paragraph in list(body.iterchildren(qn("w:p"))):
        body.remove(paragraph)
    anchor = body.find(qn("w:sectPr"))
    for element in output:
        if anchor is not None:
            anchor.addprevious(element)
        else:
            body.append(element)
    buffer = io.BytesIO()
    document.save(buffer)
    return Rendered(data=buffer.getvalue(), roles=roles, simplified=simplified)


# Letter layout steps, tightest first: (body font size, line spacing as a multiple, space after paragraphs in points).
# Letters start at LETTER_DEFAULT and grow to fill the page; the steps below it exist only for letters that would
# otherwise run onto a second page. The font family and the letterhead always come from the template.
LETTER_LAYOUTS = [(10.5, 1.0, 5), (11, 1.05, 6), (11.5, 1.1, 8), (12, 1.15, 8), (12, 1.2, 10), (12, 1.2, 12),
                  (12, 1.25, 12)]
LETTER_DEFAULT = 4
LETTER_SIGN_OFF = 6             # Points between the closing and the typed name.
LETTER_MARGINS = (0.6, 0.5)     # Inches: top and bottom, left and right.


def render_letter(data: bytes, structure: TemplateStructure, name: Block, contact: Block, body: list[str],
                  layout: int | None = None) -> bytes:
    """A one-page letter on the template's letterhead, using the summary paragraph's formatting for text.

    body is [date, greeting, paragraph…, closing, name]. With a layout, the page gets the letter margins, body
    paragraphs get that font size and spacing, and the date and the sign-off get extra room.
    """
    resume = render_resume(data, structure, ResumePlan(name=name, contact=contact, summary=Block(
        role="summary", text=body[0] if body else " ", prototype=next(
            slot.index for slot in structure.slots if slot.role == "summary")), skills=[], sections={}))
    document = load(resume.data)
    paragraphs = document.paragraphs
    header = [paragraphs[index]._p for index, role in enumerate(resume.roles) if role in {"name", "contact"}]
    prototype = deepcopy(next(paragraphs[index]._p for index, role in enumerate(resume.roles) if role == "summary"))
    body_element = document.element.body
    for paragraph in list(body_element.iterchildren(qn("w:p"))):
        if paragraph not in header:
            body_element.remove(paragraph)
    anchor = body_element.find(qn("w:sectPr"))
    added = []
    for text in body:
        element = deepcopy(prototype)
        fill(document, element, Block(role="summary", text=text))
        if anchor is not None:
            anchor.addprevious(element)
        else:
            body_element.append(element)
        added.append(element)
    if layout is not None and added:
        from docx.shared import Inches, Pt
        from docx.text.paragraph import Paragraph
        size, line, after = LETTER_LAYOUTS[max(0, min(layout, len(LETTER_LAYOUTS) - 1))]
        for section in document.sections:
            section.top_margin = section.bottom_margin = Inches(LETTER_MARGINS[0])
            section.left_margin = section.right_margin = Inches(LETTER_MARGINS[1])
        last = len(added) - 1
        for index, element in enumerate(added):
            paragraph = Paragraph(element, document)
            for run in paragraph.runs:
                run.font.size = Pt(size)
            spacing = paragraph.paragraph_format
            spacing.line_spacing = line
            spacing.space_before = Pt(after * 1.5) if index == 0 else Pt(after) if index == last - 1 else Pt(0)
            spacing.space_after = Pt(0) if index in (last - 1, last) else Pt(after * 1.5) if index == 0 else Pt(after)
            if index == last:
                spacing.space_before = Pt(LETTER_SIGN_OFF)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def apply_spacing(data: bytes, roles: list[str], pages: list[int]) -> bytes:
    """Approved page-balance pass (WORD_TEMPLATE.md), applied by paragraph role on page two only."""
    document = load(data)
    section = None
    for paragraph, role, page in zip(document.paragraphs, roles, pages):
        if role == "heading":
            section = section_for(paragraph.text)
        if page < 2:
            continue
        spacing = paragraph.paragraph_format
        from docx.shared import Pt
        if role == "bullet":
            spacing.space_after = Pt(8)
        elif role == "project":
            spacing.space_after = Pt(5)
        elif role == "heading" and section in {"certifications", "education"}:
            spacing.space_before = Pt(12)
        elif role in {"certification", "education"}:
            spacing.space_before = Pt(6)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def keep_blocks(data: bytes, roles: list[str]) -> bytes:
    """Repair page flow using pagination flags, leaving the template typography and spacing intact."""
    document = load(data)
    for paragraph, role in zip(document.paragraphs, roles):
        if role in {"heading", "position", "engagement", "project"}:
            paragraph.paragraph_format.keep_with_next = True
        if role in {"heading", "position", "engagement", "project", "bullet"}:
            paragraph.paragraph_format.keep_together = True
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def plain_text(data: bytes) -> list[str]:
    return [normalize(paragraph.text) for paragraph in load(data).paragraphs]


def check_export(data: bytes, allowed: set[str], links: dict[str, str]) -> list[str]:
    """Block residual template text, hidden content, tracked changes, comments and mismatched links."""
    document = load(data)
    problems = []
    body = document.element.body
    if any(rel.reltype == RT.COMMENTS for rel in document.part.rels.values()):
        problems.append("The document contains comments.")
    for tag, label in (("w:ins", "tracked insertions"), ("w:del", "tracked deletions"),
                       ("w:moveFrom", "tracked moves"), ("w:moveTo", "tracked moves")):
        if body.findall(".//" + qn(tag)):
            problems.append(f"The document contains {label}.")
    if body.findall(".//" + qn("w:vanish")):
        problems.append("The document contains hidden text.")
    if body.findall(".//" + qn("w:txbxContent")):
        problems.append("The document contains text boxes that Nova cannot verify.")
    allowed_normalized = {normalize(item) for item in allowed}
    for section in document.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                if normalize(paragraph.text) and normalize(paragraph.text) not in allowed_normalized:
                    problems.append(f"Unapproved header or footer text remains: “{normalize(paragraph.text)[:80]}”")
    for paragraph in document.paragraphs:
        text = normalize(paragraph.text)
        if text and text not in allowed_normalized:
            problems.append(f"Text without an approved source remains: “{text[:80]}”")
        if PLACEHOLDER.search(text):
            problems.append(f"A placeholder remains: “{text[:80]}”")
        for link in paragraph.hyperlinks:
            label = normalize(link.text)
            if not link.address:
                continue
            if link.address not in links:
                problems.append(f"The link “{label}” points to an unapproved address.")
            elif normalize(links[link.address]) != label:
                problems.append(f"The link label “{label}” does not match its approved address.")
    return problems
