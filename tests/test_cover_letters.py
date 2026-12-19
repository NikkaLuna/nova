"""Cover letters: consulting-client attribution, fuller structure and balanced one-page spacing. Synthetic data."""
import math

from backend.tailoring import CoverContent, Line, blocking_issues, misattributions
from backend.word_pages import Measurement
from backend.word_template import LETTER_DEFAULT, load
from tests.test_streamlined_documents import ready
from tests.word_fixtures import FakeRenderer


def test_consulting_clients_are_never_presented_as_employers():
    clients = ["Swift Transportation", "Quantix"]
    for wrong in ("At Quantix, I engineered CDC pipelines.", "I worked for Swift Transportation on APIs.",
                  "During my time at Quantix I tuned SQL.", "As a data engineer at Swift Transportation, I built it.",
                  "I joined Quantix to lead the migration."):
        assert misattributions(wrong, clients), wrong
    for right in ("As a consultant supporting Swift Transportation, I built an automation platform.",
                  "During a consulting engagement with Quantix, I engineered CDC pipelines.",
                  "I built APIs that retrieve Swift Transportation shipment data.",
                  "As a consultant at Tekletics supporting Quantix, I tuned SQL."):
        assert not misattributions(right, clients), right


def test_letter_names_clients_as_engagements_and_blocks_employment_wording(tmp_path):
    _, docs, job, _ = ready(tmp_path)
    letter = docs.generate(job.id, "cover_letter")
    texts = [line["text"] for line in letter.content["paragraphs"]]
    assert texts[0].startswith("I am writing to apply for the Applied AI Engineer position at Fixture Health.")
    assert any(text.startswith("As a consultant supporting Harbor Demo, I ") for text in texts)
    assert sum(len(text.split()) for text in texts) <= 400 and letter.status == "ready"
    with docs.store.connect() as db:
        items = {item.id: item for item in docs.profile.items(db)}
        facts = docs._facts(db)
    wrong = CoverContent(paragraphs=[Line(text="At Harbor Demo, I built Python APIs.", origin="owner")])
    assert any("consulting client Harbor Demo" in issue for issue in blocking_issues(wrong, items, facts, job))


class SpacingRenderer(FakeRenderer):
    """Like FakeRenderer, but paragraph spacing and line spacing change the measured height."""

    def measure(self, data: bytes) -> Measurement:
        self.calls += 1
        used = 0.0
        for paragraph in load(data).paragraphs:
            spacing = paragraph.paragraph_format
            line = spacing.line_spacing if isinstance(spacing.line_spacing, float) else 1.0
            before = spacing.space_before.pt if spacing.space_before is not None else 0
            after = spacing.space_after.pt if spacing.space_after is not None else 6
            used += max(1, math.ceil(len(paragraph.text) / 95)) * 14 * line + before + after
        pages = 1 if used <= self.usable else 2
        return Measurement(pages=pages, paragraph_pages=[], fill=round(min(used, self.usable) / self.usable, 3),
                           renderer=self.name)


def test_layout_fills_most_of_one_page_with_readable_type(tmp_path):
    _, docs, job, _ = ready(tmp_path, renderer=SpacingRenderer(usable=560.0))
    roomy = docs.generate(job.id, "cover_letter")
    assert roomy.page_check["pages"] == 1 and 0.85 <= roomy.page_check["fill"] <= 0.90
    document = load(docs.export_file(roomy.id)[0].read_bytes())
    section, body = document.sections[0], document.paragraphs[4]
    assert section.left_margin.inches == section.right_margin.inches == 0.5
    assert round(section.top_margin.inches, 2) == round(section.bottom_margin.inches, 2) == 0.6
    assert body.paragraph_format.line_spacing == 1.15 and all(11.5 <= run.font.size.pt <= 12 for run in body.runs)
    _, docs, job, _ = ready(tmp_path / "tight", renderer=SpacingRenderer(usable=420.0))
    tight = docs.generate(job.id, "cover_letter")
    assert tight.content["layout"] < LETTER_DEFAULT and tight.page_check["pages"] == 1
