from app.collectors.http import CollectorError
from app.collectors.normalize import is_mbid

TEMPORARY_ERRORS = {11, 16, 29}


def _count(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


class LastFmClient:
    def __init__(self, http, api_key, base_url="https://ws.audioscrobbler.com/2.0/"):
        self.http = http
        self.api_key = api_key
        self.base_url = base_url

    @property
    def requests_made(self):
        return self.http.requests_made

    def get_artist_stats(self, mbid):
        """Returns {'listeners': int, 'playcount': int or None}, or None if there is no usable data."""
        if not is_mbid(mbid):
            raise CollectorError("Invalid MusicBrainz id.")
        data = self.http.get_json(
            self.base_url,
            {
                "method": "artist.getInfo",
                "mbid": mbid,
                "api_key": self.api_key,
                "format": "json",
                "autocorrect": 0,
            },
            accept_client_errors=True,
        )
        if not isinstance(data, dict):
            return None
        if "error" in data:
            code = data.get("error")
            if code == 6:  # the artist could not be found
                return None
            if code in TEMPORARY_ERRORS:
                raise CollectorError(f"Last.fm is temporarily unavailable (error {code}).")
            raise CollectorError(f"Last.fm error {code}: {data.get('message', '')}".strip())

        artist = data.get("artist")
        if not isinstance(artist, dict):
            return None
        returned = artist.get("mbid")
        if isinstance(returned, str) and returned and returned != mbid:
            return None  # not the artist we asked about, so we don't trust the numbers
        stats = artist.get("stats")
        if not isinstance(stats, dict):
            return None
        listeners = _count(stats.get("listeners"))
        if listeners is None:
            return None
        return {"listeners": listeners, "playcount": _count(stats.get("playcount", stats.get("plays")))}

    
    def _call(self, params):
        """One Last.fm call. Returns the parsed reply, or None when Last.fm says 'not found'."""
        data = self.http.get_json(
            self.base_url,
            {**params, "api_key": self.api_key, "format": "json"},
            accept_client_errors=True,
        )
        if not isinstance(data, dict):
            return None
        if "error" in data:
            code = data.get("error")
            if code == 6:
                return None
            if code in TEMPORARY_ERRORS:
                raise CollectorError(f"Last.fm is temporarily unavailable (error {code}).")
            raise CollectorError(f"Last.fm error {code}: {data.get('message', '')}".strip())
        return data

    def top_artists(self, country=None, tag=None, page=1, limit=50):
        """One page of a Last.fm chart, by country or by tag: [{'name', 'mbid', 'url'}, ...]."""
        if bool(country) == bool(tag):
            raise CollectorError("Choose either a country or a tag.")
        params = {"page": page, "limit": limit}
        if tag:
            params.update({"method": "tag.getTopArtists", "tag": tag})
        else:
            params.update({"method": "geo.getTopArtists", "country": country})
        data = self._call(params)
        block = data.get("topartists") if data else None
        raw = block.get("artist") if isinstance(block, dict) else None
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            return []
        artists = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            mbid = item.get("mbid")
            mbid = mbid.lower() if isinstance(mbid, str) and is_mbid(mbid.lower()) else None
            url = item.get("url")
            url = url if isinstance(url, str) and url.startswith("https://") else None
            artists.append({"name": name.strip(), "mbid": mbid, "url": url})
        return artists

    def get_artist_info(self, name):
        """Listeners, plays, id, link and top tags for an artist looked up by name, or None."""
        data = self._call({"method": "artist.getInfo", "artist": name, "autocorrect": 0})
        artist = data.get("artist") if data else None
        if not isinstance(artist, dict):
            return None
        stats = artist.get("stats")
        if not isinstance(stats, dict):
            return None
        listeners = _count(stats.get("listeners"))
        if listeners is None:
            return None
        mbid = artist.get("mbid")
        mbid = mbid.lower() if isinstance(mbid, str) and is_mbid(mbid.lower()) else None
        url = artist.get("url")
        url = url if isinstance(url, str) and url.startswith("https://") else None
        block = artist.get("tags")
        raw_tags = block.get("tag") if isinstance(block, dict) else None
        if isinstance(raw_tags, dict):
            raw_tags = [raw_tags]
        tags = []
        for tag in raw_tags if isinstance(raw_tags, list) else []:
            label = tag.get("name") if isinstance(tag, dict) else None
            if isinstance(label, str) and label.strip():
                tags.append(label.strip().lower())
        return {
            "listeners": listeners,
            "playcount": _count(stats.get("playcount")),
            "mbid": mbid,
            "url": url,
            "tags": tags[:5],
        }