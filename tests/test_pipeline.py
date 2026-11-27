import json
from datetime import date

import pytest

from src import pipeline as P


class Resp:
    def __init__(self, js, code=200):
        self.js, self.status_code = js, code
    def json(self):
        return self.js
    def raise_for_status(self):
        if self.status_code >= 400:
            raise P.requests.HTTPError(str(self.status_code))


def G(pairs, nxt=None):
    return {"meta": {"next_cursor": nxt, "cost_usd": 0.0001},
            "group_by": [{"key": k, "key_display_name": n, "count": c} for k, n, c in pairs]}


class FakeOpenAlex:
    """Routes a request to a canned answer by path + filter + group_by."""
    def __init__(self, fail_first=0):
        self.log, self.fail_first = [], fail_first

    def get(self, url, params=None, timeout=None):
        p = dict(params or {}); self.log.append((url, p))
        if self.fail_first:
            self.fail_first -= 1; return Resp({}, 429)
        path, f, g = url.replace(P.BASE, ""), p.get("filter", ""), p.get("group_by")
        if path == "/works" and g == "publication_year":
            if "is_oa:true" in f: return Resp(G([(2024, "2024", 40), (2025, "2025", 60)]))
            if "cited_by_count" in f: return Resp(G([(2024, "2024", 70)]))
            return Resp(G([(2024, "2024", 100), (2025, "2025", 120), ("unknown", "unknown", 3)]))
        if g == "authorships.countries":
            return Resp(G([("https://openalex.org/countries/BD", "Bangladesh", 999),
                           ("https://openalex.org/countries/IN", "India", 50), ("US", "United States", 80)]))
        if g == "type":
            return Resp(G([("article", "article", 90), ("preprint", "preprint", 10)]))
        if g == "primary_topic.field.id":
            if p["cursor"] == "*":
                return Resp(G([("https://openalex.org/fields/17", "Computer Science", 30)], nxt="c2"))
            return Resp(G([("https://openalex.org/fields/27", "Medicine", 20), ("unknown", "unknown", 5)]))
        if g == "primary_topic.subfield.id":
            recent = f.endswith("2023-2025")
            return Resp(G([("https://openalex.org/subfields/1702", "Artificial Intelligence", 300 if recent else 100),
                           ("https://openalex.org/subfields/2700", "General Medicine", 200 if recent else 250),
                           ("https://openalex.org/subfields/9", "New Thing", 50 if recent else 0),
                           ("https://openalex.org/subfields/8", "Tiny", 5)]))
        if path == "/institutions":
            return Resp({"meta": {"next_cursor": None}, "results": [
                {"id": "https://openalex.org/I1", "display_name": "University A", "works_count": 5000, "cited_by_count": 9,
                 "summary_stats": {"h_index": 50, "i10_index": 300, "2yr_mean_citedness": 1.23456},
                 "counts_by_year": [{"year": 2025, "works_count": 400, "cited_by_count": 1}, {"year": 2024, "works_count": 350}],
                 "geo": {"city": "Dhaka"}, "type": "education"},
                {"id": "https://openalex.org/I2", "display_name": "Tiny College", "works_count": 10}]})
        if path.startswith("/authors/"):
            if "missing" in path: return Resp({}, 404)
            return Resp({"id": "https://openalex.org/A9", "display_name": "Dr X", "works_count": 12, "cited_by_count": 34,
                         "summary_stats": {"h_index": 3}, "last_known_institutions": [{"display_name": "University A"}],
                         "counts_by_year": [{"year": 2025, "works_count": 2}]})
        if path == "/works" and "author.id" in f:
            return Resp({"meta": {"next_cursor": "x"}, "results": [
                {"display_name": f"Paper {i}", "publication_date": "2025-01-0%d" % (i + 1), "cited_by_count": i,
                 "open_access": {"is_oa": True}, "primary_location": {"source": {"display_name": "J"}}} for i in range(3)]})
        raise AssertionError(f"unexpected request {path} {p}")


CFG = {"country": "bd", "first_year": 2024, "field_years": 2, "window": 3, "min_subfield_works": 40,
       "institution_types": ["education"], "min_works": 200, "detail_top": 5}


def client(**kw):
    return P.OpenAlex(key="KEY", session=FakeOpenAlex(**kw), pause=0)


def test_key_sent_and_429_retry(monkeypatch):
    monkeypatch.setattr(P.time, "sleep", lambda s: None)
    oa = client(fail_first=2)
    nat = P.national(oa, CFG, 2026)
    assert all(p["api_key"] == "KEY" for _, p in oa.s.log)
    assert oa.calls == len(oa.s.log)
    y = {r["year"]: r for r in nat["years"]}
    assert y[2024]["works"] == 100 and y[2024]["oa_share"] == 0.4 and y[2026]["oa_share"] is None
    assert [p["code"] for p in nat["partners"]] == ["US", "IN"]          # BD itself dropped
    assert nat["partner_window"] == [2021, 2025]


def test_fields_cursor_paging():
    oa = client()
    f = P.fields(oa, CFG, 2026)
    assert f["years"] == [2025, 2026]
    assert [d["name"] for d in f["fields"]] == ["Computer Science", "Medicine"]
    assert f["fields"][0]["counts"] == [30, 30]
    assert sum(1 for _, p in oa.s.log if p.get("cursor") == "c2") == 2


def test_rising_growth_and_threshold():
    r = P.rising(client(), CFG, 2026)
    assert r["recent"] == [2023, 2025] and r["previous"] == [2020, 2022]
    by = {d["name"]: d for d in r["subfields"]}
    assert by["Artificial Intelligence"]["growth"] == 2.0
    assert by["General Medicine"]["growth"] == -0.2
    assert by["New Thing"]["growth"] is None and "Tiny" not in by
    assert r["subfields"][0]["name"] == "Artificial Intelligence"


def test_universities_filter_and_detail():
    oa = client()
    us = P.universities(oa, CFG)
    assert [u["name"] for u in us] == ["University A"]
    u = us[0]
    assert u["id"] == "I1" and u["h_index"] == 50 and u["mean_cites_2yr"] == 1.235
    assert [b["year"] for b in u["by_year"]] == [2024, 2025]
    assert u["fields"][0]["name"] == "Computer Science"
    inst_call = [p for url, p in oa.s.log if url.endswith("/institutions")][0]
    assert inst_call["filter"] == "country_code:bd,type:education"


def test_author_paths_and_tracker():
    assert P.author_path("0000-0002-1825-0097") == "/authors/orcid:0000-0002-1825-0097"
    assert P.author_path("https://orcid.org/0000-0002-1825-0097") == "/authors/orcid:0000-0002-1825-0097"
    assert P.author_path("https://openalex.org/A5023888391") == "/authors/A5023888391"
    a = P.authors(client(), ["A9", "missing"], 2)
    assert len(a) == 1 and a[0]["institution"] == "University A"
    assert len(a[0]["recent"]) == 2 and a[0]["recent"][0]["venue"] == "J"


def test_run_writes_files(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "OUT", tmp_path)
    meta = P.run(oa=client(), today=date(2026, 11, 27))
    for n in ["national", "fields", "rising", "universities", "authors", "meta"]:
        assert (tmp_path / f"{n}.json").exists()
    assert meta["partial_year"] == 2026 and meta["last_run"]["calls"] > 10



    authors = json.loads((tmp_path / "authors.json").read_text())
    assert isinstance(authors, list)                                       # depends on ids in config.toml
    assert all(a["id"] and "recent" in a for a in authors)
