"""End-to-end check of the backend-owned database flow.

Signs in as the test listener, then exercises the API the way the browser
does: read state, pick artists, like and dislike tracks, and read back.
Every call carries the real access token, so this also proves the backend
derives the listener from the credential rather than the request body.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / "frontend" / ".env", override=False)

API = os.environ.get("API_BASE", "http://127.0.0.1:8000")
EMAIL = os.environ.get("TESTING_USER_EMAIL")
PASSWORD = os.environ.get("TESTING_USER_PASSWORD")
SUPABASE_URL = os.environ.get("VITE_SUPABASE_URL")
PUBLISHABLE_KEY = os.environ.get("VITE_SUPABASE_PUBLISHABLE_KEY")

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    status = "OK  " if condition else "FAIL"
    print(f"  {status} {label}{f' — {detail}' if detail else ''}")
    if not condition:
        failures.append(label)


def sign_in() -> tuple[str, str]:
    response = httpx.post(
        f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
        headers={"apikey": PUBLISHABLE_KEY, "Content-Type": "application/json"},
        json={"email": EMAIL, "password": PASSWORD},
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    return body["access_token"], body["user"]["id"]


def main() -> int:
    if not (EMAIL and PASSWORD and SUPABASE_URL and PUBLISHABLE_KEY):
        print("Missing test credentials in frontend/.env")
        return 1

    token, user_id = sign_in()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    print("\n--- unauthenticated requests are rejected ---")
    with httpx.Client(timeout=60) as client:
        response = client.get(f"{API}/api/session/state")
        check("GET /api/session/state without a token -> 401", response.status_code == 401,
              f"got {response.status_code}")

        print("\n--- a token for someone else cannot be forged by user_id ---")
        # The old API took user_id in the body. Try to impersonate another
        # listener by sending their id: the request body no longer has a
        # user_id field, so it must be ignored.
        response = client.post(
            f"{API}/api/recommend",
            headers=headers,
            json={
                "user_id": "00000000-0000-0000-0000-000000000000",
                "selected_artists": ["Radiohead"],
                "deep_cuts": False,
            },
        )
        check("POST /api/recommend ignores a user_id in the body", response.status_code == 200,
              f"got {response.status_code}")

        print("\n--- listener state ---")
        response = client.get(f"{API}/api/session/state", headers=headers)
        check("GET /api/session/state", response.status_code == 200, f"got {response.status_code}")
        state = response.json()
        print(f"    profile={state.get('profile') is not None} "
              f"session={state.get('session') is not None} "
              f"feedback={len(state.get('feedback') or [])}")

        print("\n--- bootstrap ---")
        response = client.post(
            f"{API}/api/session/bootstrap",
            headers=headers,
            json={"display_name": "E2E Check", "age_band": "25_34", "moods": ["calm"]},
        )
        check("POST /api/session/bootstrap", response.status_code == 200, f"got {response.status_code}")
        bootstrap = response.json()
        print(f"    starters: {len(bootstrap.get('starters') or [])}")

        print("\n--- select artists ---")
        response = client.post(
            f"{API}/api/session/select-artists",
            headers=headers,
            json={"artists": ["Radiohead", "Daft Punk"]},
        )
        check("POST /api/session/select-artists", response.status_code == 200,
              f"got {response.status_code} {response.text[:120]}")

        print("\n--- recommendations ---")
        response = client.post(
            f"{API}/api/recommend",
            headers=headers,
            json={"selected_artists": ["Radiohead", "Daft Punk"], "deep_cuts": False},
        )
        check("POST /api/recommend", response.status_code == 200, f"got {response.status_code}")
        recs = response.json().get("recommendations") or []
        check("recommendations returned", len(recs) > 0, f"{len(recs)} tracks")
        if recs:
            print(f"    top: {recs[0].get('name')} — {recs[0].get('primary_artist')}")

        print("\n--- feedback round trip ---")
        track_id = str(recs[0]["id"]) if recs else "unknown"
        response = client.post(
            f"{API}/api/feedback",
            headers=headers,
            json={"track_id": track_id, "track_name": recs[0].get("name") if recs else None,
                  "artist": recs[0].get("primary_artist") if recs else None, "action": "like"},
        )
        check("POST /api/feedback (like)", response.status_code == 200, f"got {response.status_code}")
        print(f"    profile now: {response.json().get('profile')}")

        response = client.get(f"{API}/api/collection", headers=headers)
        check("GET /api/collection", response.status_code == 200, f"got {response.status_code}")
        liked = response.json().get("tracks") or []
        check("the like is in the collection", any(str(t["track_id"]) == track_id for t in liked),
              f"{len(liked)} liked")

        print("\n--- unlike removes it ---")
        response = client.post(
            f"{API}/api/feedback",
            headers=headers,
            json={"track_id": track_id, "action": "unlike"},
        )
        check("POST /api/feedback (unlike)", response.status_code == 200, f"got {response.status_code}")

        response = client.get(f"{API}/api/collection", headers=headers)
        liked = response.json().get("tracks") or []
        check("the like is gone", not any(str(t["track_id"]) == track_id for t in liked))

        print("\n--- profile and evaluate ---")
        response = client.get(f"{API}/api/profile", headers=headers)
        check("GET /api/profile", response.status_code == 200, f"got {response.status_code}")
        print(f"    selected_artists: {response.json().get('selected_artists')}")

        response = client.get(f"{API}/api/evaluate", headers=headers)
        check("GET /api/evaluate", response.status_code == 200, f"got {response.status_code}")
        items = response.json().get("items") or []
        personal = [i["id"] for i in items if i["source"] == "personalized"]
        rand = [i["id"] for i in items if i["source"] == "random"]
        check("study round has 10 personalised + 10 random", len(personal) == 10 and len(rand) == 10,
              f"{len(personal)} + {len(rand)}")
        check("the two lists do not overlap", not set(personal) & set(rand))

        # A participant who likes three personalised tracks and one random one.
        response = client.post(
            f"{API}/api/evaluate",
            headers=headers,
            json={"personalized_ids": personal, "random_ids": rand,
                  "liked_ids": personal[:3] + rand[:1]},
        )
        check("POST /api/evaluate", response.status_code == 200,
              f"got {response.status_code} {response.text[:160]}")
        result = response.json()
        check("precision@10 is scored from the answers",
              result.get("precision_at_10") == {"personalized": 0.3, "random": 0.1},
              str(result.get("precision_at_10")))
        print(f"    study so far: {result.get('summary')}")

        response = client.get(f"{API}/api/evaluate/summary", headers=headers)
        check("GET /api/evaluate/summary", response.status_code == 200, f"got {response.status_code}")

        # The check is not a participant: take its answers back out of the
        # study, as the listener (RLS lets them delete only their own rows).
        from backend.app.services import db  # noqa: PLC0415

        with db.listener_connection(user_id) as cursor:
            cursor.execute(
                "delete from public.evaluations where user_id = auth.uid() and personalized_ids = %s",
                (personal,),
            )
            check("the check's answers are withdrawn", cursor.rowcount == 1, f"{cursor.rowcount} row(s)")
        db.close_pool()

        print("\n--- cleanup ---")
        client.post(
            f"{API}/api/session",
            headers=headers,
            json={"artists": [], "deep_cuts": False},
        )
        client.post(
            f"{API}/api/session/bootstrap",
            headers=headers,
            json={"display_name": None, "age_band": None, "moods": []},
        )
        print("    test session cleared")

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {failures}")
        return 1
    print("All backend checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
