"""Check dictionaries, owned markup and untranslated-string inventory."""

from html.parser import HTMLParser
import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "medaevora_evidence/v10/static"
LEGACY_HTML = STATIC.parent.parent / "v9/static/index.html"
HAN = re.compile(r"[\u3400-\u9fff]")


def load(path):
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                raise ValueError(f"{path}: duplicate key {key!r}")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)


def markup_signature(text):
    return [
        tag.lower() for tag in re.findall(r"<\s*(/?[a-z][\w-]*)\b[^<>]*>", text, re.I)
    ]


class LegacyShell(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels = set()

    def handle_data(self, data):
        if HAN.search(data):
            self.labels.add(data.strip())

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if (
                name in {"aria-label", "placeholder", "title"}
                and value
                and HAN.search(value)
            ):
                self.labels.add(value.strip())


def main():
    directory = STATIC / "locales"
    registry = load(directory / "index.json")
    if not {"zh-CN", "en-US"} <= registry.keys():
        raise ValueError("Required locale is missing")
    source = load(directory / "zh-CN.json")
    for locale in registry:
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", locale):
            raise ValueError(f"Invalid locale tag {locale}")
        catalog = load(directory / f"{locale}.json")
        if source.keys() != catalog.keys():
            raise ValueError(
                f"{locale}: missing {source.keys() - catalog.keys()} or extra {catalog.keys() - source.keys()}"
            )
        for key, value in catalog.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{locale}: empty value {key!r}")
            if locale == "en-US" and value == source[key]:
                raise ValueError(f"{locale}: unchanged source copy {key!r}")
            if markup_signature(value) != markup_signature(source[key]):
                raise ValueError(f"{locale}: markup mismatch {key!r}")
            for token in re.findall(r"\{[A-Za-z_]+\}", source[key]):
                if value.count(token) != source[key].count(token):
                    raise ValueError(f"{locale}: placeholder mismatch {key!r}")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for label in re.findall(r'data-l10n(?:-aria|-title|-placeholder)?="([^"]+)"', html):
        if label not in source:
            raise ValueError(f"Missing shell label {label}")
    parser = LegacyShell()
    parser.feed(LEGACY_HTML.read_text(encoding="utf-8"))
    if missing := parser.labels - source.keys():
        raise ValueError(f"Unenrolled V9 static labels: {sorted(missing)}")
    print(f"V9 static labels enrolled: {len(parser.labels)}/{len(parser.labels)}.")
    js = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("studio*.js"))
    )
    fragments = {s for s in re.findall(r"[\u3400-\u9fff]+", js)}
    print(f"{len(registry)} locale packs × {len(source)} matching keys.")
    print(
        f"V10 source contains {len(fragments)} distinct contiguous Han fragments (including identifiers, fallbacks and translated labels)."
    )
    print(
        "Pack parity measures enrolled keys only. It does not measure whole-product coverage."
    )


if __name__ == "__main__":
    main()
