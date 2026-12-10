import unittest
from unittest.mock import Mock, patch

from backend.app.services import deezer


def _response(data):
    """A Deezer response carrying the given ``data`` list."""
    response = Mock()
    response.status_code = 200
    response.raise_for_status.return_value = None
    response.json.return_value = {"data": data}
    return response


def _track(preview="https://example.test/preview.mp3", title="Track", artist="Artist"):
    return {
        "title": title,
        "preview": preview,
        "album": {"title": "Album", "cover_xl": "https://example.test/cover.jpg"},
        "artist": {"name": artist, "picture_xl": "https://example.test/artist.jpg"},
    }


class _FakeDeezer:
    """A Deezer that answers by endpoint and query.

    The lookup ladder asks several different questions, so a mock that
    returns the same answer to all of them cannot describe a real
    outcome. This one serves whatever the test put under a URL or a
    query and records what it was asked.
    """

    def __init__(self, by_url=None, by_query=None):
        self.by_url = by_url or {}
        self.by_query = by_query or {}
        self.calls = []

    def __call__(self, url, params=None):
        params = params or {}
        self.calls.append((url, params.get("q", "")))
        if url in self.by_url:
            return _response(self.by_url[url])
        if params.get("q") in self.by_query:
            return _response(self.by_query[params["q"]])
        return _response([])


class DeezerMediaTests(unittest.TestCase):
    def setUp(self):
        deezer.clear_caches()

    def tearDown(self):
        deezer.clear_caches()

    def test_free_text_lookup_returns_cover_artist_image_and_preview(self):
        response = _response([_track()])

        with patch.object(deezer._client, "get", return_value=response) as get:
            media = deezer.track_media("Artist", "Track", "Album")

        self.assertEqual(media["preview_url"], "https://example.test/preview.mp3")
        self.assertEqual(media["album_cover_url"], "https://example.test/cover.jpg")
        self.assertEqual(media["artist_image_url"], "https://example.test/artist.jpg")
        # Free text is the primary strategy: the advanced syntax almost
        # never matches anything.
        self.assertEqual(get.call_args.kwargs["params"]["q"], "Artist Track")

    def test_a_loose_match_is_rejected(self):
        # "Varien" comes back as "Various Artists" - that is not the track
        # that was asked for, so it must not be shown as if it were.
        # Deezer does know the artist, so no title-only fallback applies.
        fake = _FakeDeezer(
            by_query={
                "Varien Track": [_track(artist="Various Artists")],
                'artist:"Varien" track:"Track"': [_track(artist="Various Artists")],
            },
            by_url={deezer.DEEZER_ARTIST_URL: [{"name": "Varien"}]},
        )

        with patch.object(deezer._client, "get", side_effect=fake):
            media = deezer.track_media("Varien", "Track", "Album")

        self.assertEqual(media["album_cover_url"], "")
        self.assertEqual(media["preview_url"], "")

    def test_title_only_match_is_used_when_deezer_does_not_know_the_artist(self):
        # The dataset credits cover versions to the performer, so Deezer has
        # never heard of the artist - but the work itself is still there.
        fake = _FakeDeezer(
            by_query={
                "Track": [
                    {
                        "title": "Track",
                        "preview": "https://example.test/cover-version.mp3",
                        "album": {
                            "title": "Album",
                            "cover_xl": "https://example.test/cover.jpg",
                        },
                        "artist": {"name": "Original Act"},
                    }
                ]
            },
            by_url={deezer.DEEZER_ARTIST_URL: [{"name": "Some Other Act"}]},
        )

        with patch.object(deezer._client, "get", side_effect=fake) as get:
            media = deezer.track_media("Knut Reiersrud", "Track", "Album")

        self.assertEqual(media["preview_url"], "https://example.test/cover-version.mp3")
        self.assertEqual(media["album_cover_url"], "https://example.test/cover.jpg")
        self.assertEqual(get.call_args.kwargs["params"]["q"], "Track")

    def test_album_query_is_used_when_track_search_has_no_match(self):
        # Nothing matches the track, and the artist is one Deezer knows, so
        # the last resort is the album - artwork only, no preview.
        fake = _FakeDeezer(
            by_url={
                deezer.DEEZER_SEARCH_ALBUM_URL: [
                    {
                        "title": "Album",
                        "album": {
                            "title": "Album",
                            "cover_xl": "https://example.test/album.jpg",
                        },
                        "artist": {"name": "Artist"},
                    }
                ],
                deezer.DEEZER_ARTIST_URL: [{"name": "Artist"}],
            },
        )

        with patch.object(deezer._client, "get", side_effect=fake) as get:
            media = deezer.track_media("Artist", "Track", "Album")

        self.assertEqual(media["album_cover_url"], "https://example.test/album.jpg")
        self.assertEqual(media["preview_url"], "")
        self.assertIn(deezer.DEEZER_SEARCH_ALBUM_URL, [call.args[0] for call in get.call_args_list])

    def test_artist_lookup_returns_photo(self):
        response = _response([{"picture_xl": "https://example.test/artist.jpg"}])

        with patch.object(deezer._client, "get", return_value=response):
            media = deezer.artist_image("Artist")

        self.assertEqual(media["image_url"], "https://example.test/artist.jpg")

    def test_a_failing_request_returns_empty_media(self):
        with patch.object(deezer._client, "get", side_effect=deezer.httpx.HTTPError("down")):
            media = deezer.track_media("Artist", "Track", "Album")

        self.assertEqual(media["album_cover_url"], "")
        self.assertEqual(media["preview_url"], "")
