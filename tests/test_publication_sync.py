import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_scripts"))
import sync_publications as sync
import notify_publications as followup

CONFIG = {"orcid": "0009-0000-1827-1480", "family_name": "Govindarajan", "given_names": ["Kavin", "Kavin M."],
          "trusted_coauthors": ["Vermillion", "Panagou"], "affiliations": ["University of Michigan"],
          "default_preview": "IVE_Diagram.jpg", "assignee": "kmgovind"}
BIB = '''---
---
@inproceedings{existing,
  author = {Govindarajan, Kavin M. and Vermillion, Chris},
  title = {Persistent Robot Control},
  year = {2027},
  arxiv = {2610.12345},
  note = {(Under Review)},
  pdf = {my-paper.pdf},
  preview = {custom.png},
  ppt = {talk.pptx},
  code = {https://github.com/example/code},
  website = {/projects/example/},
  selected = {true}
}
'''


def record(title="New Robot Paper", source="arxiv", identifier="2612.12345"):
    fields = {"author": "Govindarajan, Kavin M. and Vermillion, Chris", "title": title, "year": "2026"}
    if source == "arxiv":
        fields.update(arxiv=identifier, pdf="https://arxiv.org/pdf/" + identifier)
    else:
        fields.update(doi=identifier, journal="Verified Journal", volume="4", number="2", pages="1--9")
    return {"kind": "unpublished" if source == "arxiv" else "article", "fields": fields, "source": source, "title": title}


class PublicationSyncTests(unittest.TestCase):
    def test_no_changes_preserves_original_bibtex(self):
        result, tasks, keys = sync.synchronize(BIB, [], CONFIG, [])
        self.assertEqual(result, BIB)
        self.assertEqual(tasks, [])
        self.assertEqual(keys, [])

    def test_custom_fields_and_under_review_year_survive_arxiv_refresh(self):
        r = record("Persistent Robot Control", identifier="2610.12345")
        output, _, keys = sync.synchronize(BIB, [r], CONFIG, [])
        entry = sync.parse_bib(output)[1][0]
        for field in ["preview", "ppt", "code", "website", "selected", "pdf", "year", "note"]:
            self.assertEqual(entry.fields[field], sync.parse_bib(BIB)[1][0].fields[field])
        self.assertEqual(keys, [])

    def test_new_paper_gets_default_ive_preview_and_one_persistent_task(self):
        output, tasks, keys = sync.synchronize(BIB, [record()], CONFIG, [])
        self.assertEqual(len(keys), 1)
        e = next(e for e in sync.parse_bib(output)[1] if e.key == keys[0])
        self.assertEqual(e.fields["preview"], "IVE_Diagram.jpg")
        self.assertEqual(e.fields["selected"], "false")
        output2, tasks2, keys2 = sync.synchronize(output, [record()], CONFIG, tasks)
        self.assertEqual(output2, output)
        self.assertEqual(tasks, tasks2)
        self.assertEqual(keys2, [])

    def test_journal_and_preprint_deduplicate_and_preserve_free_pdf(self):
        arxiv = record()
        published = record(source="crossref", identifier="10.1234/paper")
        output, tasks, keys = sync.synchronize(BIB, [published, arxiv], CONFIG, [])
        self.assertEqual(len(keys), 1)
        e = next(e for e in sync.parse_bib(output)[1] if e.key == keys[0])
        self.assertEqual(e.kind, "article")
        self.assertEqual(e.fields["doi"], "10.1234/paper")
        self.assertEqual(e.fields["arxiv"], "2612.12345")
        self.assertEqual(e.fields["pdf"], "https://arxiv.org/pdf/2612.12345")
        self.assertNotIn("note", e.fields)
        self.assertEqual(tasks[0]["doi"], "10.1234/paper")

    def test_verified_doi_updates_status_and_pagination_not_custom_fields(self):
        r = record("Persistent Robot Control", source="crossref", identifier="10.1234/final")
        output, tasks, keys = sync.synchronize(BIB, [r], CONFIG, [])
        e = sync.parse_bib(output)[1][0]
        self.assertNotIn("note", e.fields)
        self.assertEqual(e.fields["pages"], "1--9")
        self.assertEqual(e.fields["ppt"], "talk.pptx")
        self.assertEqual(e.fields["preview"], "custom.png")
        self.assertEqual(tasks, [])

    def test_nearby_title_is_not_merged_by_fuzzy_guess(self):
        output, _, keys = sync.synchronize(BIB, [record("Persistent Robot Control II")], CONFIG, [])
        self.assertEqual(len(keys), 1)
        self.assertEqual(len(sync.parse_bib(output)[1]), 2)

    def test_different_dois_are_not_merged_by_title(self):
        existing = BIB.replace('  arxiv = {2610.12345},', '  doi = {10.1234/old},')
        _, _, keys = sync.synchronize(existing, [record("Persistent Robot Control", "crossref", "10.1234/new")], CONFIG, [])
        self.assertEqual(len(keys), 1)

    def test_author_formatting_doi_case_and_early_access_status(self):
        r = record("Persistent Robot Control", source="crossref", identifier="10.1234/final")
        r["fields"].pop("volume")
        r["fields"]["author"] = "Govindarajan, Kavin M and Vermillion, Christopher"
        output, _, _ = sync.synchronize(BIB, [r], CONFIG, [])
        e = sync.parse_bib(output)[1][0]
        self.assertEqual(e.fields["author"], sync.parse_bib(BIB)[1][0].fields["author"])
        self.assertEqual(e.fields["note"], "Early access")
        r["fields"]["doi"] = "10.1234/FINAL"
        output2, _, _ = sync.synchronize(output, [r], CONFIG, [])
        self.assertEqual(output2, output)

    def test_namesake_without_corroboration_is_rejected(self):
        self.assertFalse(sync.ours([{"given": "Kavin", "family": "Govindarajan"}], CONFIG))
        self.assertTrue(sync.ours([{"given": "Kavin", "family": "Govindarajan"}, {"given": "Chris", "family": "Vermillion"}], CONFIG))
        self.assertTrue(sync.ours([{"ORCID": "https://orcid.org/0009-0000-1827-1480"}], CONFIG))
        self.assertFalse(sync.ours([{"given": "Rama", "family": "Govindarajan"}, {"family": "Vermillion"}], CONFIG))

    def test_bad_bibtex_fails_before_mutation(self):
        with self.assertRaises(ValueError):
            sync.parse_bib(BIB.replace("{Persistent Robot Control}", "{Persistent Robot Control"))
        with self.assertRaises(ValueError):
            sync.parse_bib(BIB + BIB)

    def test_safe_nested_metadata_roundtrip(self):
        r = record(sync.bib_text("A & B: 50% {control} #1"))
        output, _, _ = sync.synchronize(BIB, [r], CONFIG, [])
        self.assertEqual(len(sync.parse_bib(output)[1]), 2)

    def test_ignored_identifier_is_not_added(self):
        config = dict(CONFIG, ignore_arxiv=["2612.12345"])
        output, _, keys = sync.synchronize(BIB, [record()], config, [])
        self.assertEqual(keys, [])
        self.assertEqual(output, BIB)

    def test_all_sources_failing_raises(self):
        class Offline:
            email = "example@example.org"
            warnings = []
            def get(self, *args): return None
            def crossref(self, *args): return None
        with self.assertRaises(RuntimeError):
            sync.discover(Offline(), dict(CONFIG, author="Kavin M. Govindarajan"), [])

    def test_arxiv_xml_identity_filter_and_version_removal(self):
        xml = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2612.12345v2</id><title>Test Paper</title><published>2026-12-01T00:00:00Z</published><author><name>Kavin M. Govindarajan</name></author><author><name>Chris Vermillion</name></author></entry></feed>'''
        result = sync.arxiv_records(xml, CONFIG)
        self.assertEqual(result[0]["fields"]["arxiv"], "2612.12345")


class FollowupTests(unittest.TestCase):
    def test_task_requires_thumbnail_review_even_with_default(self):
        task = {"task_id": "abc", "key": "paper", "title": "New Paper", "doi": "10.1234/new"}
        body = followup.issue_body(task, CONFIG, "kmgovind/kmgovind.github.io")
        self.assertIn("Replace the default IVE diagram", body)
        self.assertIn("presentation", body)
        self.assertIn("@kmgovind", body)

    def test_closed_task_is_not_recreated(self):
        task = {"task_id": "abc", "key": "paper", "title": "New Paper", "doi": "10.1234/new"}
        class Fake:
            calls = 0
            def issues(self): return [{"body": followup.marker(task), "state": "closed"}]
            def request(self, *args): self.calls += 1
        fake = Fake()
        self.assertEqual(followup.notify(fake, [task], CONFIG, "owner/repo"), [])
        self.assertEqual(fake.calls, 0)

    def test_notification_retry_uses_persistent_queue_without_duplicates(self):
        task = {"task_id": "abc", "key": "paper", "title": "New Paper", "doi": "10.1234/new"}
        class Fake:
            def __init__(self): self.saved = []
            def issues(self): return list(self.saved)
            def request(self, path, body):
                self.saved.append(dict(body, html_url="https://github.com/owner/repo/issues/1"))
                return self.saved[-1]
        client = Fake()
        self.assertEqual(len(followup.notify(client, [task], CONFIG, "owner/repo")), 1)
        self.assertEqual(followup.notify(client, [task], CONFIG, "owner/repo"), [])
        self.assertEqual(client.saved[0]["assignees"], ["kmgovind"])


if __name__ == "__main__":
    unittest.main()
