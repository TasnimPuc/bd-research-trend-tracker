"""Bangladesh research trends from OpenAlex -> docs/data/*.json (read by the GitHub Pages dashboard).

Needs a free OpenAlex API key (required since Feb 2026): export OPENALEX_API_KEY=...
Every number comes from server-side `group_by` / entity counts, so a full run is ~70 list calls
(well inside the free daily budget).

    python -m src.pipeline              # everything
    python -m src.pipeline --only authors
"""
from __future__ import annotations

import argparse, json, os, sys, time, tomllib
from datetime import date, datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/data"
BASE = "https://api.openalex.org"


def short(oid: str | None) -> str | None:
    """https://openalex.org/I123 -> I123"""
    return oid.rsplit("/", 1)[-1] if oid else oid


class OpenAlex:
    def __init__(self, key: str | None = None, session=None, retries: int = 5, pause: float = 0.12):
        self.key = key if key is not None else os.environ.get("OPENALEX_API_KEY", "")
        self.s = session or requests.Session()
        self.retries, self.pause = retries, pause
        self.calls, self.cost = 0, 0.0

    def get(self, path: str, **params) -> dict:
        if self.key:
            params["api_key"] = self.key
        for i in range(self.retries):
            r = self.s.get(f"{BASE}{path}", params=params, timeout=60)
            self.calls += 1
            if r.status_code == 429 or r.status_code >= 500:
                if i == self.retries - 1:
                    r.raise_for_status()
                time.sleep(min(60, 2 ** i * 3))
                continue
            r.raise_for_status()
            js = r.json()
            self.cost += float((js.get("meta") or {}).get("cost_usd") or 0)
            time.sleep(self.pause)
            return js
        raise RuntimeError("unreachable")

    def groups(self, path: str, **params) -> list[dict]:
        """All groups of a single-field group_by (cursor paging, 200 per page)."""
        out, cursor = [], "*"
        while cursor:
            js = self.get(path, cursor=cursor, **params)
            out += js.get("group_by") or []
            cursor = (js.get("meta") or {}).get("next_cursor")
        return out

    def items(self, path: str, limit: int | None = None, **params) -> list[dict]:
        out, cursor = [], "*"
        while cursor and (limit is None or len(out) < limit):
            js = self.get(path, per_page=100 if limit is None else min(100, limit), cursor=cursor, **params)
            out += js.get("results") or []
            cursor = (js.get("meta") or {}).get("next_cursor")
        return out[:limit] if limit else out


def gmap(groups: list[dict], keyfn=lambda k: k) -> dict:
    return {keyfn(g["key"]): g["count"] for g in groups if g.get("key") not in (None, "unknown", -111, "-111")}


# ----------------------------------------------------------------------------- national
def national(oa: OpenAlex, cfg: dict, this_year: int) -> dict:
    c, y0 = cfg["country"], cfg["first_year"]
    base = f"institutions.country_code:{c},publication_year:{y0}-{this_year}"
    total = gmap(oa.groups("/works", filter=base, group_by="publication_year"), int)
    oa_ = gmap(oa.groups("/works", filter=base + ",is_oa:true", group_by="publication_year"), int)
    cites = gmap(oa.groups("/works", filter=base + ",cited_by_count:>0", group_by="publication_year"), int)
    years = list(range(y0, this_year + 1))
    rows = [{"year": y, "works": total.get(y, 0), "oa": oa_.get(y, 0), "cited": cites.get(y, 0),
             "oa_share": round(oa_.get(y, 0) / total[y], 4) if total.get(y) else None} for y in years]
    w0 = this_year - 5
    partners = oa.groups("/works", filter=f"institutions.country_code:{c},publication_year:{w0}-{this_year - 1}",
                         group_by="authorships.countries")
    partners = sorted(({"code": short(g["key"]).upper(), "name": g["key_display_name"], "works": g["count"]}
                       for g in partners if short(str(g["key"])).lower() not in (c, "unknown")),
                      key=lambda d: -d["works"])[:25]
    types = [{"type": g["key_display_name"], "works": g["count"]} for g in
             oa.groups("/works", filter=f"institutions.country_code:{c},publication_year:{this_year - 5}-{this_year - 1}",
                       group_by="type")]
    return {"years": rows, "partners": partners, "partner_window": [w0, this_year - 1],
            "types": sorted(types, key=lambda d: -d["works"])}


# ----------------------------------------------------------------------------- fields
def fields(oa: OpenAlex, cfg: dict, this_year: int) -> dict:
    c, n = cfg["country"], cfg["field_years"]
    years = list(range(this_year - n + 1, this_year + 1))
    names, mat = {}, {}
    for y in years:
        for g in oa.groups("/works", filter=f"institutions.country_code:{c},publication_year:{y}",
                           group_by="primary_topic.field.id"):
            if g["key"] in (None, "unknown"):
                continue
            k = short(g["key"]); names[k] = g["key_display_name"]
            mat.setdefault(k, {})[y] = g["count"]
    out = [{"id": k, "name": names[k], "counts": [mat[k].get(y, 0) for y in years]} for k in mat]
    out.sort(key=lambda d: -sum(d["counts"]))
    return {"years": years, "fields": out}


def rising(oa: OpenAlex, cfg: dict, this_year: int) -> dict:
    """Subfield growth: last `window` complete years vs the `window` years before."""
    c, w = cfg["country"], cfg["window"]
    recent = (this_year - w, this_year - 1)
    prev = (this_year - 2 * w, this_year - w - 1)

    def grab(a, b):
        gs = oa.groups("/works", filter=f"institutions.country_code:{c},publication_year:{a}-{b}",
                       group_by="primary_topic.subfield.id")
        return {short(g["key"]): (g["key_display_name"], g["count"]) for g in gs if g["key"] not in (None, "unknown")}

    r, p = grab(*recent), grab(*prev)
    tot_r, tot_p = sum(v[1] for v in r.values()) or 1, sum(v[1] for v in p.values()) or 1
    rows = []
    for k, (name, nr) in r.items():
        np_ = p.get(k, (name, 0))[1]
        if nr < cfg["min_subfield_works"]:
            continue
        rows.append({"id": k, "name": name, "recent": nr, "previous": np_,
                     "growth": round((nr - np_) / np_, 4) if np_ else None,
                     "share_change": round(nr / tot_r - np_ / tot_p, 5)})
    rows.sort(key=lambda d: (d["growth"] is None, -(d["growth"] or 0)))
    return {"recent": list(recent), "previous": list(prev), "subfields": rows}


# ----------------------------------------------------------------------------- universities
def universities(oa: OpenAlex, cfg: dict) -> list[dict]:
    flt = f"country_code:{cfg['country']},type:{'|'.join(cfg['institution_types'])}"
    insts = oa.items("/institutions", filter=flt,
                     select="id,display_name,works_count,cited_by_count,summary_stats,counts_by_year,homepage_url,type,geo")
    out = []
    for i in insts:
        if (i.get("works_count") or 0) < cfg["min_works"]:
            continue
        s = i.get("summary_stats") or {}
        out.append({
            "id": short(i["id"]), "name": i["display_name"], "type": i.get("type"),
            "works": i.get("works_count", 0), "citations": i.get("cited_by_count", 0),
            "h_index": s.get("h_index"), "i10_index": s.get("i10_index"),
            "mean_cites_2yr": round(s["2yr_mean_citedness"], 3) if s.get("2yr_mean_citedness") is not None else None,
            "city": (i.get("geo") or {}).get("city"), "homepage": i.get("homepage_url"),
            "by_year": sorted(({"year": c["year"], "works": c.get("works_count", 0), "cites": c.get("cited_by_count", 0)}
                               for c in i.get("counts_by_year") or []), key=lambda d: d["year"]),
        })
    out.sort(key=lambda d: -d["works"])
    for u in out[: cfg["detail_top"]]:
        gs = oa.groups("/works", filter=f"authorships.institutions.lineage:{u['id']}", group_by="primary_topic.field.id")
        u["fields"] = sorted(({"name": g["key_display_name"], "works": g["count"]} for g in gs
                              if g["key"] not in (None, "unknown")), key=lambda d: -d["works"])[:8]
    return out


# ----------------------------------------------------------------------------- authors
def author_path(a: str) -> str:
    a = a.strip()
    if a.startswith("https://openalex.org/"):
        a = short(a)
    if "orcid.org/" in a:
        a = a.split("orcid.org/")[-1]
    if len(a) == 19 and a.count("-") == 3:      # bare ORCID 0000-0000-0000-0000
        return f"/authors/orcid:{a}"
    return f"/authors/{a}"


def authors(oa: OpenAlex, ids: list[str], n_recent: int) -> list[dict]:
    out = []
    for a in ids:
        try:
            js = oa.get(author_path(a))
        except requests.HTTPError as e:
            print(f"author {a}: {e}", file=sys.stderr); continue
        aid, s = short(js["id"]), js.get("summary_stats") or {}
        works = oa.items("/works", limit=n_recent, filter=f"author.id:{aid}", sort="publication_date:desc",
                         select="id,display_name,publication_date,doi,cited_by_count,primary_location,open_access")
        inst = (js.get("last_known_institutions") or [{}])
        out.append({
            "id": aid, "name": js.get("display_name"), "orcid": js.get("orcid"),
            "institution": (inst[0] or {}).get("display_name") if inst else None,
            "works": js.get("works_count", 0), "citations": js.get("cited_by_count", 0),
            "h_index": s.get("h_index"), "i10_index": s.get("i10_index"),
            "by_year": sorted(({"year": c["year"], "works": c.get("works_count", 0), "cites": c.get("cited_by_count", 0)}
                               for c in js.get("counts_by_year") or []), key=lambda d: d["year"]),
            "recent": [{"title": w.get("display_name"), "date": w.get("publication_date"), "doi": w.get("doi"),
                        "cites": w.get("cited_by_count", 0), "oa": (w.get("open_access") or {}).get("is_oa"),
                        "venue": (((w.get("primary_location") or {}).get("source")) or {}).get("display_name")}
                       for w in works],
        })
    return out


# ----------------------------------------------------------------------------- run
def write(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def run(only: list[str] | None = None, oa: OpenAlex | None = None, today: date | None = None) -> dict:
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    oc, ac = cfg["openalex"], cfg.get("authors", {})
    oa = oa or OpenAlex()
    if not oa.key:
        print("WARNING: OPENALEX_API_KEY not set - keyless budget is tiny, run may fail with 429.", file=sys.stderr)
    y = (today or date.today()).year
    steps = {
        "national": lambda: national(oa, oc, y),
        "fields": lambda: fields(oa, oc, y),
        "rising": lambda: rising(oa, oc, y),
        "universities": lambda: universities(oa, oc),
        "authors": lambda: authors(oa, ac.get("ids", []), ac.get("recent_works", 8)),
    }
    done = []
    for name, fn in steps.items():
        if only and name not in only:
            continue
        t = time.time(); write(name, fn()); done.append(name)
        print(f"{name:<13} ok  ({time.time() - t:.1f}s, {oa.calls} calls so far)")
    meta_path = OUT / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta.update({"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "country": oc["country"].upper(),
                 "current_year": y, "partial_year": y, "source": "OpenAlex (CC0)",
                 "last_run": {"steps": done, "calls": oa.calls, "cost_usd": round(oa.cost, 4)}})
    write("meta", meta)
    print(f"done: {oa.calls} calls, ~${oa.cost:.4f}")
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", choices=["national", "fields", "rising", "universities", "authors"])
    run(ap.parse_args().only)
