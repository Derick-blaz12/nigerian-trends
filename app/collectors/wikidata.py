import re

from app.collectors.http import CollectorError
from app.collectors.normalize import is_mbid

ENDPOINT = "https://query.wikidata.org/sparql"

# singer, musician, rapper, singer-songwriter, record producer
OCCUPATIONS = "wd:Q177220 wd:Q639669 wd:Q2252262 wd:Q488205 wd:Q183945"
MAX_TAGS = 5

QUERY = """
SELECT ?p ?pLabel (SAMPLE(?mbid) AS ?mb) (SAMPLE(?article) AS ?wiki)
       (GROUP_CONCAT(DISTINCT ?genreLabel; separator="|") AS ?genres) WHERE {
  VALUES ?occ { %OCCUPATIONS% }
  ?p wdt:P31 wd:Q5 ; wdt:P27 wd:Q1033 ; wdt:P106 ?occ ; wdt:P569 ?born .
  FILTER(YEAR(?born) >= %BORN_FROM% && YEAR(?born) <= %BORN_TO%)
  OPTIONAL { ?p wdt:P434 ?mbid }
  OPTIONAL { ?article schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> }
  FILTER(BOUND(?mbid) || BOUND(?article))
  OPTIONAL { ?p wdt:P136 ?genre . ?genre rdfs:label ?genreLabel . FILTER(LANG(?genreLabel) = "en") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
GROUP BY ?p ?pLabel
ORDER BY ?p
LIMIT %LIMIT%
"""


def build_query(born_from, born_to, limit):
    return (
        QUERY.replace("%OCCUPATIONS%", OCCUPATIONS)
        .replace("%BORN_FROM%", str(int(born_from)))
        .replace("%BORN_TO%", str(int(born_to)))
        .replace("%LIMIT%", str(int(limit)))
    )


def _value(row, key):
    cell = row.get(key)
    value = cell.get("value") if isinstance(cell, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


class WikidataClient:
    def __init__(self, http, endpoint=ENDPOINT):
        self.http = http
        self.endpoint = endpoint

    @property
    def requests_made(self):
        return self.http.requests_made

    def nigerian_musicians(self, born_from=1985, born_to=2007, limit=1000):
        """Nigerian singers, rappers and producers with a MusicBrainz id or an English Wikipedia page."""
        data = self.http.get_json(
            self.endpoint,
            {"query": build_query(born_from, born_to, limit), "format": "json"},
        )
        if data is None:
            return []
        try:
            rows = data["results"]["bindings"]
        except (KeyError, TypeError):
            raise CollectorError("Wikidata sent an answer we don't understand.") from None
        if not isinstance(rows, list):
            raise CollectorError("Wikidata sent an answer we don't understand.")

        people, seen = [], set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            entity = _value(row, "p")
            name = _value(row, "pLabel")
            if not entity or not name:
                continue
            qid = entity.rsplit("/", 1)[-1]
            if not re.fullmatch(r"Q\d+", qid) or re.fullmatch(r"Q\d+", name) or qid in seen:
                continue
            seen.add(qid)

            mbid = (_value(row, "mb") or "").lower()
            mbid = mbid if is_mbid(mbid) else None
            article = _value(row, "wiki")
            url = article if article and article.startswith("https://") else f"https://www.wikidata.org/wiki/{qid}"
            tags = []
            for label in (_value(row, "genres") or "").split("|"):
                label = label.strip().lower()
                if label and label not in tags:
                    tags.append(label)
            people.append({"qid": qid, "name": name, "mbid": mbid, "url": url, "tags": tags[:MAX_TAGS]})
        return people