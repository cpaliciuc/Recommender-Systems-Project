"""Tests for the recommender's pure building blocks.

They use small hand-made arrays, so they run offline without the dataset.
"""

import unittest

import numpy as np
import pandas as pd

from backend.app.services.data import base_title, version_duplicate_mask
from backend.app.services.recommender import (
    EXPLORATION_SLOTS,
    MAX_LIKED_REFERENCES,
    PROFILE_LABEL,
    allocate_fairly,
    cap_per_artist,
    describe_match,
    exploration_round,
    exploration_targets,
    matching_features,
    precision_at_k,
    reference_points,
)


class ReferencePointsTest(unittest.TestCase):
    profiles = {
        "Rock": np.array([0.5, 0.9, 0.1, 0.0, 0.5, 0.5]),
        "Jazz": np.array([0.5, 0.2, 0.8, 0.1, 0.3, 0.4]),
    }

    def test_artists_are_references(self):
        refs, labels, _ = reference_points(["Rock", "Jazz"], self.profiles, None, None)
        self.assertEqual(labels, ["Rock", "Jazz"])
        self.assertEqual(len(refs), 2)

    def test_unknown_and_repeated_artists_are_skipped(self):
        _, labels, _ = reference_points(["Rock", "Nobody", "Rock"], self.profiles, None, None)
        self.assertEqual(labels, ["Rock"])

    def test_unmoved_profile_adds_nothing(self):
        start = np.full(6, 0.4)
        _, labels, _ = reference_points(["Rock"], self.profiles, start, start.copy())
        self.assertNotIn(PROFILE_LABEL, labels)

    def test_profile_joins_once_feedback_moved_it(self):
        start = np.full(6, 0.4)
        moved = start + 0.05
        _, labels, _ = reference_points(["Rock"], self.profiles, moved, start)
        self.assertEqual(labels, ["Rock", PROFILE_LABEL])

    def test_profile_alone_when_no_artists(self):
        start = np.full(6, 0.4)
        refs, labels, _ = reference_points([], self.profiles, start, start)
        self.assertEqual(labels, [PROFILE_LABEL])
        np.testing.assert_allclose(refs[0], start)

    def test_nothing_to_go_on(self):
        refs, labels, _ = reference_points([], self.profiles, None, None)
        self.assertEqual((refs, labels), ([], []))

    def test_liked_tracks_are_references_by_their_own_sound(self):
        liked = [("Song by Folk Singer", np.array([0.4, 0.95, 0.05, 0.0, 0.6, 0.6]))]
        refs, labels, kinds = reference_points(["Jazz"], self.profiles, None, None, liked)
        self.assertEqual(labels, ["Jazz", "Song by Folk Singer"])
        self.assertEqual(kinds, ["artist", "liked"])
        np.testing.assert_allclose(refs[1], liked[0][1])

    def test_only_the_most_recent_likes_steer(self):
        liked = [(f"Song {i}", np.full(6, i / 20)) for i in range(15)]
        _, labels, _ = reference_points([], self.profiles, None, None, liked)
        self.assertEqual(labels, [f"Song {i}" for i in range(MAX_LIKED_REFERENCES)])


class CapPerArtistTest(unittest.TestCase):
    def test_keeps_at_most_two_per_artist_in_order(self):
        order = np.array([5, 1, 3, 0, 2, 4])
        codes = np.array([0, 0, 1, 0, 1, 0])  # artist of each row
        capped = cap_per_artist(order, codes, 2)
        # Artist 0 rows in order: 5, 1, 3, 0 -> keep 5, 1. Artist 1: 2, 4.
        self.assertEqual(capped.tolist(), [5, 1, 2, 4])

    def test_empty(self):
        self.assertEqual(cap_per_artist(np.array([], dtype=int), np.array([]), 2).size, 0)


class AllocateFairlyTest(unittest.TestCase):
    def test_single_reference_is_plain_top_n(self):
        order = np.arange(20)
        nearest = np.zeros(20, dtype=int)
        self.assertEqual(allocate_fairly(order, nearest, 1, 10).tolist(), list(range(10)))

    def test_dense_reference_cannot_take_every_slot(self):
        # Rows 0..14 sit near reference 0 and score highest; 15..29 near 1.
        order = np.arange(30)
        nearest = np.array([0] * 15 + [1] * 15)
        chosen = allocate_fairly(order, nearest, 2, 10)
        self.assertEqual(sorted(nearest[chosen].tolist()), [0] * 5 + [1] * 5)
        # Still in score order, best of each reference first.
        self.assertEqual(chosen.tolist(), [0, 1, 2, 3, 4, 15, 16, 17, 18, 19])

    def test_every_reference_gets_a_slot_when_they_fit(self):
        order = np.arange(40)
        nearest = np.array([0] * 30 + [1] * 5 + [2] * 5)
        chosen = allocate_fairly(order, nearest, 3, 10)
        self.assertEqual(set(nearest[chosen].tolist()), {0, 1, 2})
        self.assertEqual(len(chosen), 10)

    def test_short_reference_is_filled_from_the_rest(self):
        order = np.arange(12)
        nearest = np.array([0] * 11 + [1])
        chosen = allocate_fairly(order, nearest, 2, 10)
        self.assertEqual(len(chosen), 10)
        self.assertIn(11, chosen.tolist())

    def test_more_references_than_slots_takes_each_ones_best(self):
        order = np.arange(24)
        nearest = np.repeat(np.arange(12), 2)  # 12 references, 2 rows each
        chosen = allocate_fairly(order, nearest, 12, 10)
        self.assertEqual(len(set(nearest[chosen].tolist())), 10)


class MatchingFeaturesTest(unittest.TestCase):
    means = np.full(6, 0.5)

    def test_prefers_close_and_characteristic_features(self):
        reference = np.array([0.5, 0.15, 0.9, 0.5, 0.5, 0.5])
        track = np.array([0.1, 0.17, 0.86, 0.5, 0.9, 0.5])
        features = [item["feature"] for item in matching_features(track, reference, self.means)]
        self.assertEqual(features, ["acousticness", "energy"])

    def test_falls_back_to_smallest_gap(self):
        reference = np.zeros(6)
        track = np.array([0.5, 0.4, 0.9, 0.9, 0.9, 0.9])
        features = [item["feature"] for item in matching_features(track, reference, self.means)]
        self.assertEqual(features, ["energy", "danceability"])

    def test_reason_for_a_liked_track(self):
        text = describe_match(
            "Going Nowhere by Elliott Smith",
            [{"feature": "energy", "track": 0.2, "reference": 0.19}],
            0.94,
            kind="liked",
        )
        self.assertEqual(
            text, "Because you liked Going Nowhere by Elliott Smith: energy 0.20 vs 0.19 · 94% match"
        )

    def test_reason_formats_tempo_in_bpm(self):
        text = describe_match(
            "Norah Jones",
            [{"feature": "tempo", "track": 0.4, "reference": 0.42}],
            0.93,
        )
        self.assertEqual(text, "Close to Norah Jones: tempo 100 vs 105 BPM · 93% match")


class RepeatedVersionsTest(unittest.TestCase):
    def test_base_title_strips_version_markers(self):
        self.assertEqual(base_title("Hey Jude - Remastered 2015"), "hey jude")
        self.assertEqual(base_title("Come Together (Remastered 2009)"), "come together")
        self.assertEqual(base_title("Song [Live]"), "song")
        self.assertEqual(base_title("Satisfaction - Mono Version"), "satisfaction")

    def test_base_title_keeps_real_titles(self):
        self.assertEqual(base_title("Live Forever"), "live forever")
        self.assertEqual(base_title("Wildschütz - Räp - Live"), "wildschütz - räp")
        self.assertEqual(base_title("Lose Yourself - From 8 Mile"), "lose yourself - from 8 mile")

    def test_plain_title_survives_its_versions(self):
        names = pd.Series(["Song - Live", "Song", "Song (Remastered)", "Other", "Song"])
        artists = np.array([0, 0, 0, 0, 1])
        mask = version_duplicate_mask(names, artists)
        # Artist 0 keeps "Song" (row 1); artist 1's "Song" is its own song.
        self.assertEqual(mask.tolist(), [True, False, True, False, False])

    def test_only_version_is_kept(self):
        names = pd.Series(["Fading - Live"])
        mask = version_duplicate_mask(names, np.array([0]))
        self.assertEqual(mask.tolist(), [False])


class ExplorationTest(unittest.TestCase):
    means = np.full(6, 0.5)

    def test_explores_only_after_passes_without_a_like(self):
        self.assertEqual(exploration_round(0, 2), 0)
        self.assertEqual(exploration_round(1, 9), 0)
        self.assertEqual(exploration_round(0, 3), 1)
        self.assertEqual(exploration_round(0, 7), 2)

    def test_first_round_probes_the_moods_farthest_from_the_references(self):
        # A quiet, sad, still reference: the loud, happy, danceable corner is farthest.
        ref = np.array([0.25, 0.25, 0.5, 0.5, 0.25, 0.5])  # dance, energy, ..., valence
        first = exploration_targets([ref], self.means, count=1)[0]
        self.assertEqual((first[0], first[1], first[4]), (0.75, 0.75, 0.75))

    def test_rounds_walk_through_all_eight_moods(self):
        ref = np.full(6, 0.5)
        seen = set()
        for round_number in (1, 2, 3):
            for point in exploration_targets([ref], self.means, EXPLORATION_SLOTS, round_number):
                seen.add((point[0], point[1], point[4]))
        self.assertEqual(len(seen), 8)


class PrecisionTest(unittest.TestCase):
    def test_precision_at_k(self):
        self.assertEqual(precision_at_k(["a", "b", "c", "d"], {"a", "d", "z"}, k=4), 0.5)
        self.assertEqual(precision_at_k([], {"a"}, k=0), 0.0)


if __name__ == "__main__":
    unittest.main()
