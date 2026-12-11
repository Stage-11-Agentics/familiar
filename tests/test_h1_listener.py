import json

from familiar import listener as fl
from familiar import people as fpeople


def test_cards_count_includes_person_cards(tmp_path):
    people = fpeople.People([{"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies things.",
                              "look_for": "Tall.", "openers": ["Hello?"], "photos": [{"src": "m.jpg"}]}])
    folder = fl.Folder(tmp_path, people=people)
    folder.transcript(0.0, 2.0, "Hi, I'm Mara Quillfeather.")
    folder.transcript(3.0, 5.0, "Hi, I'm Mara Quillfeather.")     # once per person per session
    written = [json.loads(x) for x in (tmp_path / "cards.jsonl").read_text().splitlines()]
    assert [c["kind"] for c in written] == ["person"]
    assert folder.cards == len(written) == 1
