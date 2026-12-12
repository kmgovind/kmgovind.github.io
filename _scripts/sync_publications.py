#!/usr/bin/env python3
"""Monthly bibliography synchronization. Standard library only; no credentials needed."""
import argparse
import copy
import datetime as dt
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Entry:
    kind: str
    key: str
    fields: dict
    raw: str = ""
    original: dict = None


def norm(value):
    value = html.unescape(value)
    value = re.sub(r"\[Tentative Title\]", "", value, flags=re.I)
    value = unicodedata.normalize("NFKD", value).casefold()
    return "".join(c for c in value if c.isalnum())


def doi(value):
    value = re.sub(r"^https?://(?:dx\.)?doi.org/", "", value.strip(), flags=re.I)
    return value.lower() if re.match(r"^10\.\d{4,9}/\S+$", value, re.I) else ""


def arxiv_id(value):
    match = re.search(r"(?:arxiv\.org/(?:abs|pdf)/)?(\d{4}\.\d{4,5})(?:v\d+)?", value)
    return match[1] if match else ""


def braced(text, pos, quote=False):
    """Read a balanced BibTeX value, respecting escaped braces and quotes."""
    start = pos
    if quote:
        pos += 1
        while pos < len(text):
            if text[pos] == "\\":
                pos += 2
            elif text[pos] == '"':
                return text[start + 1:pos], pos + 1
            else:
                pos += 1
    else:
        depth = 1
        pos += 1
        while pos < len(text):
            c = text[pos]
            if c == "\\":
                pos += 2
                continue
            depth += (c == "{") - (c == "}")
            if depth == 0:
                return text[start + 1:pos], pos + 1
            pos += 1
    raise ValueError("Unbalanced BibTeX value; leaving the bibliography untouched")


def parse_bib(text):
    entries = []
    matches = list(re.finditer(r"(?m)^@(\w+)\s*\{\s*([^,\s]+)\s*,", text))
    if not matches:
        raise ValueError("No bibliography entries found")
    prefix = text[:matches[0].start()]
    end_previous = matches[0].start()
    for m in matches:
        if text[end_previous:m.start()].strip():
            raise ValueError("Unsupported text between BibTeX entries")
        _, end = braced(text, text.index("{", m.start()))
        body = text[m.end():end - 1]
        fields, pos = {}, 0
        while pos < len(body):
            ws = re.match(r"[\s,]*", body[pos:])[0]
            pos += len(ws)
            if pos == len(body):
                break
            f = re.match(r"([\w-]+)\s*=\s*", body[pos:])
            if not f:
                raise ValueError(f"Unsupported BibTeX syntax in {m[2]}")
            name = f[1].lower()
            pos += f.end()
            if body[pos] in '{"':
                value, pos = braced(body, pos, body[pos] == '"')
            else:
                f = re.match(r"[^,\s]+", body[pos:])
                if not f:
                    raise ValueError(f"Invalid value for {name}")
                value = f[0]
                pos += f.end()
            if name in fields:
                raise ValueError(f"Duplicate field {name} in {m[2]}")
            fields[name] = value
            if body[pos:].lstrip().startswith("#"):
                raise ValueError("BibTeX string concatenation is unsupported")
        entries.append(Entry(m[1].lower(), m[2], fields, text[m.start():end], copy.deepcopy(fields)))
        end_previous = end
    if text[end_previous:].strip():
        raise ValueError("Unsupported trailing bibliography content")
    if len({e.key for e in entries}) != len(entries):
        raise ValueError("Duplicate bibliography keys")
    return prefix, entries


def render_bib(prefix, entries):
    blocks = []
    for e in entries:
        if e.raw and e.fields == e.original:
            blocks.append(e.raw)
        else:
            fields = ",\n".join(f"  {name:<10} = {{{value}}}" for name, value in e.fields.items())
            blocks.append(f"@{e.kind}{{{e.key},\n{fields}\n}}")
    return prefix + "\n\n".join(blocks) + "\n"


def plain(text):
    text = re.sub(r"<[^>]+>", "", html.unescape(str(text)))
    return re.sub(r"\s+", " ", text).strip()


def bib_text(text):
    text = plain(text)
    # Escape metadata as text; it is never evaluated as code or Liquid.
    escapes = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%", "&": r"\&", "#": r"\#", "_": r"\_", "$": r"\$"}
    return "".join(escapes.get(c, c) for c in text)


class Client:
    def __init__(self, email):
        self.email = email
        self.warnings = []
        self.cache = {}

    def get(self, url, json_response=True):
        if url in self.cache:
            return self.cache[url]
        request = urllib.request.Request(url, headers={
            "User-Agent": f"PublicationSync/1.0 (mailto:{self.email})",
            "Accept": "application/json" if json_response else "application/atom+xml",
        })
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    data = response.read()
                result = json.loads(data) if json_response else data
                self.cache[url] = result
                return result
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
                if isinstance(error, urllib.error.HTTPError) and error.code == 404:
                    break
                if attempt < 2:
                    time.sleep(3 * (attempt + 1))
        self.warnings.append(f"Unavailable source: {url}")
        return None

    def crossref(self, identifier):
        if not doi(identifier) or doi(identifier).startswith("10.48550/"):
            return None
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi(identifier), safe="")
        data = self.get(url + "?" + urllib.parse.urlencode({"mailto": self.email}))
        return data.get("message") if data else None


def ours(authors, config):
    for a in authors:
        if str(a.get("ORCID", "")).rstrip("/").endswith(config["orcid"]):
            return True
    matching = any(norm(a.get("family", "")) == norm(config["family_name"]) and
                   norm(a.get("given", "")) in {norm(n) for n in config["given_names"]} for a in authors)
    if not matching:
        return False
    coauthor = any(norm(a.get("family", "")) in {norm(n) for n in config["trusted_coauthors"]} for a in authors)
    affiliation = any(any(norm(name) in norm(aff.get("name", "")) for name in config["affiliations"])
                      for a in authors for aff in a.get("affiliation", []))
    return coauthor or affiliation


def from_crossref(data, config, trusted=False):
    if not data or data.get("type") not in {"journal-article", "proceedings-article", "posted-content", "book-chapter"}:
        return None
    if not trusted and not ours(data.get("author", []), config):
        return None
    title = plain((data.get("title") or [""])[0])
    authors = data.get("author", [])
    if not title or not authors:
        return None
    kind = {"journal-article": "article", "proceedings-article": "inproceedings", "book-chapter": "incollection"}.get(data["type"], "unpublished")
    fields = {"author": " and ".join(bib_text(a.get("family", "")) + ", " + bib_text(a.get("given", "")) for a in authors), "title": bib_text(title)}
    venue = plain((data.get("container-title") or [""])[0])
    if venue:
        fields["journal" if kind == "article" else "booktitle"] = bib_text(venue)
    date = data.get("published-print") or data.get("published-online") or data.get("published") or {}
    year = (date.get("date-parts") or [[]])[0]
    if year:
        fields["year"] = str(year[0])
    for source, target in [("volume", "volume"), ("issue", "number"), ("page", "pages")]:
        if data.get(source):
            value = str(data[source])
            fields[target] = re.sub(r"(?<=\d)[–-](?=\d)", "--", value) if target == "pages" else bib_text(value)
    identifier = doi(data.get("DOI", ""))
    if identifier:
        fields["doi"] = identifier
    return {"kind": kind, "fields": fields, "source": "crossref", "title": title}


def arxiv_records(xml, config):
    atom = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(xml)
    records = []
    for item in root.findall("a:entry", atom):
        names = [plain(a.findtext("a:name", "", atom)) for a in item.findall("a:author", atom)]
        authors = []
        for author, name in zip(item.findall("a:author", atom), names):
            bits = name.rsplit(" ", 1)
            if len(bits) != 2:
                continue
            authors.append({"given": bits[0], "family": bits[1], "affiliation": [{"name": author.findtext("x:affiliation", "", atom)}]})
        if not ours(authors, config):
            continue
        identifier = arxiv_id(item.findtext("a:id", "", atom))
        title = plain(item.findtext("a:title", "", atom))
        if not identifier or not title:
            continue
        fields = {"author": " and ".join(bib_text(a["family"]) + ", " + bib_text(a["given"]) for a in authors),
                  "title": bib_text(title), "year": item.findtext("a:published", "", atom)[:4],
                  "arxiv": identifier, "pdf": "https://arxiv.org/pdf/" + identifier}
        pub_doi = doi(item.findtext("x:doi", "", atom))
        if pub_doi and not pub_doi.startswith("10.48550/"):
            fields["doi"] = pub_doi
        records.append({"kind": "unpublished", "fields": fields, "title": title, "source": "arxiv"})
    return records


def discover(client, config, entries):
    records, successful_sources = [], []
    # ORCID and exact ORCID-filtered Crossref records establish identity directly.
    orcid_data = client.get(f"https://pub.orcid.org/v3.0/{config['orcid']}/works")
    if orcid_data is not None:
        successful_sources.append("ORCID")
        for group in orcid_data.get("group", []):
            for summary in group.get("work-summary", []):
                ids = summary.get("external-ids", {}).get("external-id", [])
                for identifier in ids:
                    if identifier.get("external-id-type", "").lower() == "doi":
                        record = from_crossref(client.crossref(identifier.get("external-id-value", "")), config, trusted=True)
                        if record:
                            records.append(record)
    # Author search also catches publisher deposits missing an ORCID; coauthor or
    # affiliation corroboration is mandatory before such a paper is auto-added.
    for query in [{"filter": "orcid:https://orcid.org/" + config["orcid"]}, {"query.author": config["author"]}]:
        query.update({"rows": 100, "mailto": client.email})
        # Relevance ordering is essential for the approximate author query:
        # publication-date sorting would mostly return unrelated namesakes.
        data = client.get("https://api.crossref.org/works?" + urllib.parse.urlencode(query))
        if data:
            successful_sources.append("Crossref")
            message = data.get("message", {})
            if "filter" in query and message.get("total-results", 0) > 100:
                client.warnings.append("ORCID-filtered Crossref search exceeded 100 records; increase pagination for complete coverage.")
            for item in message.get("items", []):
                record = from_crossref(item, config)
                if record:
                    records.append(record)
    query = 'au:"Kavin_Govindarajan"'
    data = client.get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"search_query": query, "start": 0, "max_results": 100, "sortBy": "submittedDate", "sortOrder": "descending"}), False)
    if data:
        try:
            found = arxiv_records(data, config)
            records.extend(found)
            successful_sources.append("arXiv")
        except ET.ParseError:
            client.warnings.append("arXiv returned invalid XML")
    # Refresh existing DOIs independently of discovery, including any newly linked
    # journal DOI on a known arXiv entry. A known identity/title is trusted here.
    identifiers = {e.fields.get("doi", "") for e in entries} | {r["fields"].get("doi", "") for r in records}
    for identifier in sorted(identifiers - {""}):
        record = from_crossref(client.crossref(identifier), config, trusted=True)
        if record:
            records.append(record)
    if not successful_sources:
        raise RuntimeError("All discovery sources failed; no files were changed")
    return records, sorted(set(successful_sources))


def match_entry(record, entries):
    f = record["fields"]
    for name, normalizer in [("doi", doi), ("arxiv", arxiv_id)]:
        value = normalizer(f.get(name, ""))
        if value:
            matches = [e for e in entries if normalizer(e.fields.get(name, "")) == value]
            if len(matches) == 1:
                return matches[0]
    matches = [e for e in entries if norm(e.fields.get("title", "")) == norm(f.get("title", ""))]
    if len(matches) == 1:
        existing = matches[0]
        if doi(existing.fields.get("doi", "")) and doi(f.get("doi", "")) and doi(existing.fields["doi"]) != doi(f["doi"]):
            return None
        return existing
    return None


def merge_record(entry, record):
    f = record["fields"]
    published = record["source"] == "crossref" and record["kind"] in {"article", "inproceedings", "incollection"}
    # Never overwrite presentation, code, thumbnail, project, selection, or local PDF fields.
    for name, value in f.items():
        if not value:
            continue
        if name == "author" and entry.fields.get(name):
            continue  # Preserve curated name spelling, initials, and surname grouping.
        if name == "doi" and doi(value) == doi(entry.fields.get(name, "")):
            continue  # DOI case changes are not substantive metadata updates.
        if name == "title" and norm(value) == norm(entry.fields.get(name, "")) and "[Tentative Title]" not in entry.fields.get(name, ""):
            continue
        if name in {"pdf", "arxiv"}:
            if not entry.fields.get(name):
                entry.fields[name] = value
        elif published or not entry.fields.get(name):
            entry.fields[name] = value
    if published:
        entry.kind = record["kind"]
        status = re.sub(r"[^a-z]", "", entry.fields.get("note", "").lower())
        if status in {"inpress", "underreview", "inpreparation", "accepted", "preprint", "earlyaccess"}:
            if record["kind"] == "article" and not entry.fields.get("volume"):
                entry.fields["note"] = "Early access"
            else:
                entry.fields.pop("note", None)
    elif record["source"] == "arxiv" and entry.kind == "unpublished":
        status = re.sub(r"[^a-z]", "", entry.fields.get("note", "").lower())
        if status == "inpreparation":
            entry.fields["title"] = f["title"]
            entry.fields["note"] = "Preprint"


def identity(fields):
    return doi(fields.get("doi", "")) or ("arxiv:" + arxiv_id(fields["arxiv"]) if fields.get("arxiv") else norm(fields["title"]))


def synchronize(text, records, config, queue):
    prefix, entries = parse_bib(text)
    new_keys = []
    ignored_dois = {doi(d) for d in config.get("ignore_dois", [])}
    ignored_arxiv = {arxiv_id(d) for d in config.get("ignore_arxiv", [])}
    # Process arXiv first so its free full-text link survives publisher enrichment.
    for r in sorted(records, key=lambda r: r["source"] != "arxiv"):
        f = r["fields"]
        if (f.get("doi") and doi(f["doi"]) in ignored_dois) or (f.get("arxiv") and arxiv_id(f["arxiv"]) in ignored_arxiv):
            continue
        e = match_entry(r, entries)
        if e:
            merge_record(e, r)
            continue
        if not f.get("author") or not f.get("title") or not re.fullmatch(r"\d{4}", f.get("year", "")):
            continue
        token = hashlib.sha256(identity(f).encode()).hexdigest()[:10]
        key = "govindarajan" + f["year"] + token
        if any(e.key == key for e in entries):
            raise ValueError("New citation key collides with an existing entry")
        fields = dict(f)
        fields["preview"] = config["default_preview"]
        fields["selected"] = "false"
        if r["kind"] == "unpublished":
            fields["note"] = "Preprint"
        elif r["kind"] == "article" and not fields.get("volume"):
            fields["note"] = "Early access"
        entries.insert(0, Entry(r["kind"], key, fields))
        new_keys.append(key)
    # Persistent queue prevents a failed notification job from losing the follow-up.
    queue = copy.deepcopy(queue)
    by_key = {e.key: e for e in entries}
    queued = {item["key"] for item in queue}
    for key in new_keys:
        if key not in queued:
            queue.append({"key": key, "task_id": hashlib.sha256(key.encode()).hexdigest()[:20]})
    for item in queue:
        e = by_key.get(item["key"])
        if e:
            item.update({"title": plain(e.fields["title"]), "doi": e.fields.get("doi", ""), "arxiv": e.fields.get("arxiv", ""), "year": e.fields.get("year", "")})
    rendered = render_bib(prefix, entries)
    parse_bib(rendered)  # Fail closed if a metadata value would corrupt BibTeX.
    return rendered, queue, new_keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", type=Path, default=Path("publication-sync-report.json"))
    args = parser.parse_args()
    root = args.root.resolve()
    config = json.loads((root / ".github/publication-sync.json").read_text())
    path, queue_path = root / config["bibliography"], root / config["followups"]
    if not (root / "assets/img/publication_preview" / config["default_preview"]).is_file():
        raise RuntimeError("Configured default thumbnail is missing")
    text = path.read_text()
    _, entries = parse_bib(text)
    queue = json.loads(queue_path.read_text()) if queue_path.exists() else []
    client = Client(config["contact_email"])
    records, sources = discover(client, config, entries)
    output, queue, keys = synchronize(text, records, config, queue)
    updated = {e.key: e for e in parse_bib(output)[1]}
    changes = {}
    for old in entries:
        new = updated[old.key]
        fields = {name: {"before": old.fields.get(name), "after": new.fields.get(name)}
                  for name in old.fields.keys() | new.fields.keys() if old.fields.get(name) != new.fields.get(name)}
        if old.kind != new.kind:
            fields["entry_type"] = {"before": old.kind, "after": new.kind}
        if fields:
            changes[old.key] = fields
    report = {"sources": sources, "new_keys": keys, "updated_fields": changes, "bibliography_changed": output != text,
              "warnings": client.warnings, "checked_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    if not args.dry_run:
        path.write_text(output)
        queue_path.write_text(json.dumps(queue, indent=2, ensure_ascii=False) + "\n")
        # A monthly heartbeat commit also prevents GitHub's idle public-repository
        # scheduler from silently disabling checks during long publication gaps.
        state = {"last_successful_month": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m"), "sources": sources}
        (root / config["state"]).write_text(json.dumps(state, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    for warning in client.warnings:
        print("::warning::" + warning)
    return 0


if __name__ == "__main__":
    sys.exit(main())
