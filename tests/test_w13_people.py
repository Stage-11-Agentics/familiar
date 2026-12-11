"""(w13) A person's own words with their inline links reach the phone beside the plain ones."""
import json

from familiar import people as fp


def entry(**site):
    return {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "site_profile": site}


def test_the_marked_words_ride_beside_the_plain_ones_only_when_the_file_has_them(tmp_path):
    path = tmp_path / "people.json"
    marked = entry(line="Founder, Lab", line_md="Founder, [Lab](https://lab.example)",
                   about="One.\n\nTwo  paras.", about_md="One [link](https://a.example).\n\nTwo  paras.")
    plain = dict(entry(line="Researcher", line_md="", about_md=7), slug="ines-okonkwo", name="Ines Okonkwo")
    path.write_text(json.dumps({"people": [marked, plain]}))
    ppl = fp.load(path)
    site = ppl.card(ppl.by_slug["mara-quillfeather"])["person"]["site_profile"]
    assert (site["line"], site["line_md"]) == ("Founder, Lab", "Founder, [Lab](https://lab.example)")
    assert site["about_md"] == "One [link](https://a.example).\n\nTwo paras."
    bare = ppl.card(ppl.by_slug["ines-okonkwo"])["person"]["site_profile"]
    assert bare == {"line": "Researcher", "about": "", "links": [], "url": ""}
