from html.parser import HTMLParser
from pathlib import Path

EXPECTED = ["method", "chronology", "casebook", "telemetry", "comparison", "execution"]
ROOT = Path(__file__).resolve().parent


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.sections, self.references = [], [], []

    def handle_starttag(self, tag, pairs):
        fields = dict(pairs)
        assert tag not in {"script", "iframe", "form", "object", "embed"}
        assert not any(name.lower().startswith("on") for name in fields)
        if "id" in fields:
            self.ids.append(fields["id"])
        if tag == "section":
            self.sections.append(fields["id"])
        self.references.extend(fields[name] for name in ("href", "src") if name in fields)


page = Page()
page.feed((ROOT / "index.html").read_text(encoding="utf-8"))
assert page.sections == EXPECTED
assert len(page.ids) == len(set(page.ids))
assert all(("".join(("#", section))) in page.references for section in EXPECTED)
for reference in page.references:
    if reference.startswith("#"):
        assert reference[1:] in page.ids, reference
    else:
        assert reference == "style.css" and (ROOT / reference).is_file()
assert "url(" not in (ROOT / "style.css").read_text(encoding="utf-8").lower()
print(f"PASS: {len(page.sections)} sections; {len(page.references)} local references; no executable or external resources.")
