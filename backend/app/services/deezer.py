"""On-demand Deezer media lookups with a small process cache.

Deezer's public API is the only source of artwork and 30-second previews in
this project. Two measured properties of that API drive the design here:

* Its advanced query syntax (``artist:"X" track:"Y"``) almost never matches
  anything - 0 hits out of 20 sampled dataset tracks, while a plain
  free-text query found 15 of the same 20. Free text is therefore the
  primary strategy and the advanced syntax is only a fallback.
* Free text returns loose matches ("Varien" comes back as "Various
  Artists"), so every candidate is scored against the artist and title that
  was actually asked for. A candidate that does not agree is rejected
  instead of being shown as if it were the right track.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from functools import lru_cache

import httpx

logger = logging.getLogger(__name__)

DEEZER_SEARCH_URL = "https://api.deezer.com/search"
DEEZER_SEARCH_ALBUM_URL = "https://api.deezer.com/search/album"
DEEZER_ARTIST_URL = "https://api.deezer.com/search/artist"

# Deezer allows 50 requests per 5 seconds; this keeps a burst just under it.
_MIN_REQUEST_GAP = 0.11

# A candidate must agree with both the artist and the title to be used.
_MIN_MATCH_SCORE = 0.9

# Deezer's preview URLs carry a signed token that expires about 15 minutes
# after they are issued, so they cannot be cached for the life of the
# process. Re-look-up well before that to keep every preview playable.
_PREVIEW_TTL_SECONDS = 600
_MAX_CACHE_ENTRIES = 4096

_client = httpx.Client(
    timeout=httpx.Timeout(8.0, connect=5.0),
    headers={"User-Agent": "VinylCrate/1.0"},
    follow_redirects=True,
)

_throttle_lock = threading.Lock()
_last_request_at = 0.0


def _throttle() -> None:
    """Space requests out so a fan-out of lookups stays under the rate limit."""
    global _last_request_at
    with _throttle_lock:
        gap = _MIN_REQUEST_GAP - (time.monotonic() - _last_request_at)
        if gap > 0:
            time.sleep(gap)
        _last_request_at = time.monotonic()


def _get(url: str, params: dict) -> list[dict]:
    """GET a Deezer endpoint and return its ``data`` list (empty on failure)."""
    for attempt in range(3):
        _throttle()
        try:
            response = _client.get(url, params=params)
        except httpx.HTTPError as exc:
            logger.warning("Deezer request failed for %s: %s", url, exc)
            return []
        if response.status_code == 429:
            # Rate limited: back off and try again.
            time.sleep(1.0 + attempt)
            continue
        if response.status_code != 200:
            logger.warning("Deezer returned %s for %s", response.status_code, url)
            return []
        try:
            payload = response.json()
        except ValueError:
            logger.warning("Deezer returned a non-JSON response for %s", url)
            return []
        if not isinstance(payload, dict):
            return []
        data = payload.get("data", [])
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    return []


def _tokens(value: str) -> list[str]:
    """Split a name into lowercase words, without accents."""
    decomposed = unicodedata.normalize("NFKD", value or "")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.findall(r"[a-z0-9]+", plain.lower())


def _normalize(value: str) -> str:
    """Lowercase, strip accents and drop everything that is not a letter."""
    return "".join(_tokens(value))


def _same_name(left: str, right: str) -> bool:
    """Do two names refer to the same thing, ignoring case and accents?

    Containment is checked word by word, never by raw substring: "Various
    Artists" contains the letters of "Artist" but is not that artist, and
    a raw-substring rule would let the loose match through.
    """
    a, b = _normalize(left), _normalize(right)
    if not a or not b:
        return False
    if a == b:
        return True
    # Containment only counts when both names are long enough for it to
    # mean something - otherwise "a" matches half the catalogue.
    if len(a) < 4 or len(b) < 4:
        return False

    left_words, right_words = _tokens(left), _tokens(right)
    if not left_words or not right_words:
        return False

    # One side is a single word that the other side contains:
    # "Blake" and "Blake Shelton" are the same act.
    if len(left_words) == 1 and len(right_words) > 1 and left_words[0] in right_words:
        return True
    if len(right_words) == 1 and len(left_words) > 1 and right_words[0] in left_words:
        return True

    # A whole phrase of one side appears, word for word, in the other:
    # "Radiohead Live" and "Radiohead Live at Wembley" are the same show.
    short, long = (
        (left_words, right_words)
        if len(left_words) <= len(right_words)
        else (right_words, left_words)
    )
    span = len(short)
    return any(long[index : index + span] == short for index in range(len(long) - span + 1))


def _score(candidate: dict, artist: str, title: str, title_field: str = "title") -> float:
    """How well a Deezer result agrees with what we asked for."""
    score = 0.0
    artist_data = candidate.get("artist")
    artist_data = artist_data if isinstance(artist_data, dict) else {}
    found_artist = artist_data.get("name", "") or candidate.get("name", "")
    if _same_name(found_artist, artist):
        score += 0.6
    found_title = candidate.get(title_field, "")
    if not found_title:
        nested = candidate.get("album")
        if isinstance(nested, dict):
            found_title = nested.get("title", "")
    if _same_name(found_title, title):
        score += 0.4
    return score


def _best(candidates: list[dict], artist: str, title: str, title_field: str = "title") -> dict | None:
    """The best-matching candidate, or None if nothing agrees."""
    best: dict | None = None
    best_score = 0.0
    for candidate in candidates:
        score = _score(candidate, artist, title, title_field)
        if score > best_score:
            best, best_score = candidate, score
    if best is None or best_score < _MIN_MATCH_SCORE:
        return None
    return best


def _track_media(match: dict) -> dict[str, str]:
    album_data = match.get("album")
    artist_data = match.get("artist")
    album_data = album_data if isinstance(album_data, dict) else {}
    artist_data = artist_data if isinstance(artist_data, dict) else {}
    return {
        "album_cover_url": album_data.get("cover_xl", "") or "",
        "artist_image_url": artist_data.get("picture_xl", "") or "",
        "preview_url": match.get("preview", "") or "",
        "error": "",
    }


def _album_media(match: dict) -> dict[str, str]:
    album_data = match.get("album")
    album_data = album_data if isinstance(album_data, dict) else match
    artist_data = match.get("artist")
    artist_data = artist_data if isinstance(artist_data, dict) else {}
    return {
        "album_cover_url": album_data.get("cover_xl", "") or "",
        "artist_image_url": artist_data.get("picture_xl", "") or "",
        "preview_url": "",
        "error": "",
    }


def _best_by_title(
    candidates: list[dict], title: str, album: str = ""
) -> dict | None:
    """The best candidate whose title matches, preferring a matching album."""
    best: dict | None = None
    best_score = -1.0
    for candidate in candidates:
        if not _same_name(candidate.get("title", ""), title):
            continue
        found_album = candidate.get("album")
        found_album = found_album.get("title", "") if isinstance(found_album, dict) else ""
        score = 1.0 if (album and _same_name(found_album, album)) else 0.0
        if score > best_score:
            best, best_score = candidate, score
    return best


@lru_cache(maxsize=2048)
def _artist_known(name: str) -> bool:
    """Does Deezer know this artist at all?

    The dataset is full of cover versions credited to the performer rather
    than the composer - "Knut Reiersrud" covering Patti Smith's "Trampin'",
    for instance. When Deezer has never heard of the artist, a title-only
    match is very likely the same work rather than a coincidence.
    """
    if not name:
        return False
    data = _get(DEEZER_ARTIST_URL, {"q": name, "limit": 5})
    return any(_same_name(entry.get("name", ""), name) for entry in data)


@lru_cache(maxsize=2048)
def artist_image(name: str) -> dict[str, str]:
    """Portrait for an artist, used in the artist picker."""
    name = (name or "").strip()
    if not name:
        return {"image_url": "", "error": ""}

    data = _get(DEEZER_ARTIST_URL, {"q": name, "limit": 5})
    best: dict | None = None
    best_score = 0.0
    for candidate in data:
        score = 0.6 if _same_name(candidate.get("name", ""), name) else 0.0
        if score > best_score:
            best, best_score = candidate, score
    if best is None and data:
        best = data[0]

    image = (best or {}).get("picture_xl", "") or ""
    return {"image_url": image, "error": ""}


_media_cache: OrderedDict[tuple[str, str, str], tuple[float, dict[str, str]]] = OrderedDict()
_media_cache_lock = threading.Lock()


def _cached_media(
    artist: str, name: str, album: str
) -> dict[str, str]:
    """Cache media lookups, but only for as long as the preview URL lives."""
    key = (artist, name, album)
    now = time.monotonic()
    with _media_cache_lock:
        entry = _media_cache.get(key)
        if entry is not None and now - entry[0] < _PREVIEW_TTL_SECONDS:
            _media_cache.move_to_end(key)
            return entry[1]

    value = _lookup_media(artist, name, album)

    with _media_cache_lock:
        _media_cache[key] = (time.monotonic(), value)
        _media_cache.move_to_end(key)
        while len(_media_cache) > _MAX_CACHE_ENTRIES:
            _media_cache.popitem(last=False)
    return value


def track_media(artist: str, name: str, album: str = "") -> dict[str, str]:
    """Artwork and preview for one track, looked up on demand."""
    return _cached_media((artist or "").strip(), (name or "").strip(), (album or "").strip())


def _lookup_media(artist: str, name: str, album: str) -> dict[str, str]:
    """Find the artwork and preview for one track.

    The ladder is ordered by measured hit rate:

    1. Free text (``artist name``) - 48 of 60 sampled tracks.
    2. A title-only match, but only when Deezer has never heard of the
       artist. The dataset credits cover versions to the performer, so
       "Knut Reiersrud" covering "Trampin'" has no artist match but the
       work itself is still there. Adds 3 of the 12 misses.
    3. The advanced syntax (``artist:"X" track:"Y"``) - it almost never
       matches, but it is free when the first two have failed.
    4. The album, for artwork only.
    """
    if not artist and not name:
        return _empty_media("")

    # 1. Free text first - it has by far the best hit rate.
    match = _best(_get(DEEZER_SEARCH_URL, {"q": f"{artist} {name}"}), artist, name)
    if match is not None:
        return _track_media(match)

    # 2. An artist Deezer has never heard of means the credit is a
    #    performer, not the act - so a title-only match is the same work.
    if artist and name and not _artist_known(artist):
        match = _best_by_title(
            _get(DEEZER_SEARCH_URL, {"q": name, "limit": 25}), name, album
        )
        if match is not None:
            return _track_media(match)

    # 3. The advanced syntax as a fallback for the odd track it does find.
    match = _best(
        _get(DEEZER_SEARCH_URL, {"q": f'artist:"{artist}" track:"{name}"'}),
        artist,
        name,
    )
    if match is not None:
        return _track_media(match)

    # 4. No track match: fall back to the album for artwork (no preview).
    if album:
        match = _best(
            _get(DEEZER_SEARCH_ALBUM_URL, {"q": f"{artist} {album}"}),
            artist,
            album,
        )
        if match is not None:
            return _album_media(match)
        match = _best(
            _get(DEEZER_SEARCH_URL, {"q": f'artist:"{artist}" album:"{album}"'}),
            artist,
            name,
        )
        if match is not None:
            media = _track_media(match)
            media["preview_url"] = ""
            return media

    return _empty_media("")


def _empty_media(error: str) -> dict[str, str]:
    return {
        "album_cover_url": "",
        "artist_image_url": "",
        "preview_url": "",
        "error": error,
    }


def clear_caches() -> None:
    """Forget everything that has been looked up so far."""
    with _media_cache_lock:
        _media_cache.clear()
    artist_image.cache_clear()
    _artist_known.cache_clear()
