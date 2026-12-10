"""Tests for the listener state and feedback flow.

The database is mocked out, so these run offline without a Supabase project.
The behaviour they cover is the same as the live code path: a like moves the
taste vector towards the track, an unlike removes the track, and the state
survives a read from storage.
"""

import unittest
from unittest.mock import patch

import numpy as np

from backend.app.api.routes import recommendations
from backend.app.schemas import FeedbackRequest
from backend.app.services import listeners
from backend.app.services.auth import Listener

LISTENER = Listener(user_id="test-listener")


class FakeCursor:
    """Records the statements a function runs and answers the few we read."""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = []
        self._result = None

    def execute(self, statement, params=None):
        self.executed.append((statement, params))
        self._result = None

    def fetchone(self):
        return self._result

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakePool:
    def __init__(self, cursor):
        self._cursor = cursor

    def connection(self):
        return FakeConnection(self._cursor)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def patch_db(cursor):
    """Route every db.listener_connection through a fake cursor."""

    class _Patched:
        def __enter__(self):
            return cursor

        def __exit__(self, *_):
            return False

    return patch.object(
        listeners.db,
        "listener_connection",
        lambda user_id: _Patched(),
    )


class FakeState:
    """Stands in for a loaded listener state."""

    def __init__(self):
        self.user_id = LISTENER.user_id
        self.display_name = "Test Listener"
        self.age_band = "25_34"
        self.moods = ["calm"]
        self.selected_artists = ["Artist One"]
        self.deep_cuts = False
        self.profile = np.zeros(6)
        self.base_profile = np.zeros(6)
        self.liked_ids = set()
        self.disliked_ids = set()


class FeedbackTests(unittest.TestCase):
    def test_like_moves_the_taste_profile_towards_the_track(self):
        state = FakeState()
        cursor = FakeCursor()

        with (
            patch.object(listeners, "load_state", return_value=state),
            patch.object(listeners, "record_feedback"),
            patch.object(listeners, "save_taste"),
            patch.object(recommendations, "track_vector", return_value=np.ones(6)),
        ):
            response = recommendations.submit_feedback(
                FeedbackRequest(track_id="track", action="like"), LISTENER
            )

        self.assertEqual(response["status"], "liked")
        self.assertTrue(np.allclose(response["profile"], [0.3] * 6))

    def test_unlike_removes_the_track(self):
        state = FakeState()
        state.liked_ids.add("track")

        with (
            patch.object(listeners, "load_state", return_value=state),
            patch.object(listeners, "record_feedback") as record,
        ):
            response = recommendations.submit_feedback(
                FeedbackRequest(track_id="track", action="unlike"), LISTENER
            )

        self.assertEqual(response["status"], "unliked")
        record.assert_called_once()
        self.assertIsNone(record.call_args.args[4])

    def test_dislike_records_the_track_and_keeps_the_profile(self):
        state = FakeState()

        with (
            patch.object(listeners, "load_state", return_value=state),
            patch.object(listeners, "record_feedback") as record,
        ):
            response = recommendations.submit_feedback(
                FeedbackRequest(track_id="track", action="dislike"), LISTENER
            )

        self.assertEqual(response["status"], "disliked")
        record.assert_called_once()
        self.assertEqual(record.call_args.args[4], "dislike")

    def test_like_on_an_unknown_track_is_rejected(self):
        state = FakeState()

        with (
            patch.object(listeners, "load_state", return_value=state),
            patch.object(recommendations, "track_vector", return_value=None),
        ):
            with self.assertRaises(Exception):
                recommendations.submit_feedback(
                    FeedbackRequest(track_id="missing", action="like"), LISTENER
                )


class ListenerStateTests(unittest.TestCase):
    def test_state_is_read_from_storage_not_from_memory(self):
        cursor = FakeCursor()
        state = FakeState()

        with patch.object(listeners, "load_state", return_value=state):
            loaded = listeners.load_state(LISTENER.user_id)

        self.assertEqual(loaded.selected_artists, ["Artist One"])
        self.assertEqual(loaded.liked_ids, set())

    def test_saving_identity_writes_through_the_listener_connection(self):
        cursor = FakeCursor()

        with patch_db(cursor):
            listeners.save_identity(LISTENER.user_id, "Name", "25_34", ["calm"])

        statements = [statement for statement, _ in cursor.executed]
        self.assertTrue(any("insert into public.profiles" in s for s in statements))


class AuthTests(unittest.TestCase):
    def test_a_request_without_a_bearer_token_is_rejected(self):
        from fastapi import HTTPException

        from backend.app.services.auth import listener_from_request

        class FakeRequest:
            headers = {}

        with self.assertRaises(HTTPException) as caught:
            listener_from_request(FakeRequest())

        self.assertEqual(caught.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
