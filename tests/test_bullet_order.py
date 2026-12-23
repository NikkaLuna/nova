"""Manual bullet reordering: the owner's order survives saving, reopening, approval, export and page fitting."""
import copy
import json
import sqlite3
from contextlib import closing

from backend.documents import Revise
from backend.inventory import Inventory
from backend.word_template import load
from tests.test_documents import job_input
from tests.test_streamlined_documents import StrandingRenderer, bullets_of, ready
from tests.word_fixtures import FakeRenderer


def arranged(group, order):
    """What the editor's Move up and Move down buttons produce: the same lines in a new order, marked as arranged."""
    group["bullets"] = [group["bullets"][index] for index in order]
    group["owner_order"] = True


def exported_paragraphs(docs, view):
    path, _ = docs.export_file(view.id)
    return [paragraph.text for paragraph in load(path.read_bytes()).paragraphs]


def positions(paragraphs, lines):
    return [next(index for index, text in enumerate(paragraphs) if line["text"] in text) for line in lines]


def test_reordered_bullets_keep_their_order_and_metadata_through_save_reopen_approval_and_word_export(tmp_path):
    store, docs, job, _ = ready(tmp_path)
    other_job = store.add(job_input().model_copy(update={"title": "Second Fixture Engineer", "url": None}))
    other = docs.generate(other_job.id, "resume")
    inventory_before = [fact.model_dump() for fact in Inventory(store).list_facts()]
    view = docs.generate(job.id, "resume")
    assert all(group.get("owner_order") is False for group in view.content["groups"])   # Generation is unchanged.

    content = copy.deepcopy(view.content)
    group_index, group = next((index, group) for index, group in enumerate(content["groups"]) if len(group["bullets"]) >= 3)
    original = copy.deepcopy(group["bullets"])
    arranged(group, [2, 0, 1, *range(3, len(original))])
    expected = copy.deepcopy(group["bullets"])
    saved = docs.edit(view.id, Revise(revision=view.revision, content=content))

    # Every line keeps its id, text, evidence and metadata; only the order changes.
    shown = saved.content["groups"][group_index]
    assert shown["bullets"] == expected and shown["owner_order"] is True
    assert sorted(original, key=lambda line: line["id"]) == sorted(shown["bullets"], key=lambda line: line["id"])
    assert saved.status == "ready" and saved.exported and saved.approved_at
    assert saved.page_check["status"] == "verified" and saved.page_check["pages"] == 2

    # The preview, a reopened copy and the Word file all show the arranged order.
    preview_ids = [entry.get("id") for entry in saved.preview if entry.get("id") in {line["id"] for line in expected}]
    assert preview_ids == [line["id"] for line in expected]
    reopened = docs.get(view.id)
    assert reopened.content["groups"][group_index]["bullets"] == expected
    where = positions(exported_paragraphs(docs, reopened), expected)
    assert where == sorted(where)

    # The inventory and the other tailored résumé are untouched.
    assert [fact.model_dump() for fact in Inventory(store).list_facts()] == inventory_before
    assert docs.get(other.id).content == other.content and docs.get(other.id).revision == other.revision


def test_add_and_remove_still_work_alongside_reordering(tmp_path):
    _, docs, job, _ = ready(tmp_path)
    view = docs.generate(job.id, "resume")
    content = copy.deepcopy(view.content)
    group_index, group = next((index, group) for index, group in enumerate(content["groups"])
                              if len(group["bullets"]) >= 3 and group["candidates"])
    arranged(group, [1, 0, *range(2, len(group["bullets"]))])
    removed = group["bullets"].pop(2)                          # Remove returns the fact to the candidates.
    group["candidates"].insert(0, removed["fact_ids"][0])
    added_id = next(fact_id for fact_id in group["candidates"] if fact_id != removed["fact_ids"][0])
    group["candidates"].remove(added_id)                       # Add appends the chosen accomplishment.
    group["bullets"].append({"id": "owneradd01", "text": view.facts[added_id]["text"], "fact_ids": [added_id],
                             "lead_in": "", "rationale": "Added by owner", "origin": "owner"})
    expected = copy.deepcopy(group["bullets"])
    saved = docs.edit(view.id, Revise(revision=view.revision, content=content))
    shown = saved.content["groups"][group_index]
    assert shown["bullets"] == expected
    assert removed["fact_ids"][0] in shown["candidates"] and added_id not in shown["candidates"]
    if saved.exported:
        where = positions(exported_paragraphs(docs, saved), expected)
        assert where == sorted(where)


def test_page_fitting_never_adds_to_or_removes_from_an_arranged_section(tmp_path):
    _, docs, job, _ = ready(tmp_path, renderer=StrandingRenderer(limit=100, usable=330.0))
    view = docs.generate(job.id, "resume")
    filled = next(index for index, group in enumerate(view.content["groups"])
                  if any("remaining space" in line["rationale"] for line in group["bullets"]))

    def without_extra(content):
        group = content["groups"][filled]
        extra = next(line for line in group["bullets"] if "remaining space" in line["rationale"])
        group["bullets"].remove(extra)
        group["candidates"].insert(0, extra["fact_ids"][0])
        return extra["fact_ids"][0]

    # Unarranged sections behave as before: the fitter refills the spare room.
    control = copy.deepcopy(view.content)
    fact_id = without_extra(control)
    refilled = docs.edit(view.id, Revise(revision=view.revision, content=control))
    assert fact_id in {fact for line in refilled.content["groups"][filled]["bullets"] for fact in line["fact_ids"]}

    # An arranged section is left exactly as the owner set it.
    content = copy.deepcopy(refilled.content)
    without_extra(content)
    group = content["groups"][filled]
    arranged(group, list(reversed(range(len(group["bullets"])))))
    expected = copy.deepcopy(group["bullets"])
    kept = docs.edit(refilled.id, Revise(revision=refilled.revision, content=content))
    assert kept.content["groups"][filled]["bullets"] == expected


def test_overflow_in_an_arranged_resume_is_reported_instead_of_removing_bullets(tmp_path):
    _, docs, job, _ = ready(tmp_path)
    view = docs.generate(job.id, "resume")
    content = copy.deepcopy(view.content)
    for group in content["groups"]:
        arranged(group, list(reversed(range(len(group["bullets"])))))
    expected = [copy.deepcopy(group["bullets"]) for group in content["groups"]]
    docs.renderer = FakeRenderer(usable=120.0)                 # Far too little room for two pages.
    result = docs.edit(view.id, Revise(revision=view.revision, content=content))
    assert [group["bullets"] for group in result.content["groups"]] == expected
    assert result.page_check["status"] == "overflow" and not result.exported
    assert any("kept the bullets and order you arranged" in note for note in result.page_check["notes"])
    assert result.download_revision == view.revision           # The last finished version stays downloadable.


def test_saving_unchanged_older_content_adds_no_revision(tmp_path):
    store, docs, job, _ = ready(tmp_path)
    view = docs.generate(job.id, "resume")
    older = copy.deepcopy(view.content)
    for group in older["groups"]:
        group.pop("owner_order")                               # Stored before the field existed.
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE document_revisions SET content = ? WHERE document_id = ? AND revision = ?",
                   (json.dumps(older), view.id, view.revision))
    assert docs.revise(view.id, Revise(revision=view.revision, content=view.content)).revision == view.revision
    assert bullets_of(docs.get(view.id)) == bullets_of(view)
