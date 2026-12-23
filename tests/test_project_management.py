"""Tests for V10 Studio project rename, trash/archive, restore, and permanent delete."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from medaevora_evidence.v10 import jobs, store
from medaevora_evidence.v9 import config, web


class ProjectManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._old_studio = config.STUDIO_DIR
        self._old_cfg = config.CONFIG_FILE
        config.STUDIO_DIR = self.root / "settings"
        config.CONFIG_FILE = config.STUDIO_DIR / "studio_config.json"
        config.save_config(
            {**config._default_config(), "workspace": str(self.root / "projects")}
        )
        self._env = patch.dict(
            os.environ,
            {"METASEARCH_ACCESS_TOKEN": "", "METASEARCH_ALLOW_REMOTE": "0"},
        )
        self._env.start()
        self.client = TestClient(web.create_app())

    def tearDown(self) -> None:
        self._env.stop()
        config.STUDIO_DIR = self._old_studio
        config.CONFIG_FILE = self._old_cfg
        self.tmp.cleanup()

    def _create_project(self, title: str) -> dict:
        resp = self.client.post(
            "/api/v10/projects",
            json={
                "title": title,
                "route": "A",
                "entry": "table",
                "question": "Synthetic question",
                "metric": "RR",
                "outcome": "Primary outcome",
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_rename_archive_restore_and_permanent_delete(self) -> None:
        proj_a = self._create_project("Project Alpha")
        proj_b = self._create_project("Project Beta")
        pid_a, pid_b = proj_a["id"], proj_b["id"]

        # Create local attachment dirs for both projects.
        dir_a = store.root() / pid_a
        dir_b = store.root() / pid_b
        dir_a.mkdir(parents=True, exist_ok=True)
        dir_b.mkdir(parents=True, exist_ok=True)
        (dir_a / "sample.txt").write_text("alpha", encoding="utf-8")
        (dir_b / "sample.txt").write_text("beta", encoding="utf-8")

        # Empty title rejected.
        bad = self.client.post(
            f"/api/v10/projects/{pid_a}/rename",
            json={"title": "   ", "rev": proj_a["rev"]},
        )
        self.assertEqual(bad.status_code, 422)

        # Rename increments revision and persists history.
        renamed = self.client.post(
            f"/api/v10/projects/{pid_a}/rename",
            json={"title": "Project Alpha Renamed", "rev": proj_a["rev"]},
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        data = renamed.json()
        self.assertEqual(data["title"], "Project Alpha Renamed")
        self.assertEqual(data["rev"], proj_a["rev"] + 1)

        # Stale revision returns HTTP 409.
        stale = self.client.post(
            f"/api/v10/projects/{pid_a}/rename",
            json={"title": "Stale", "rev": proj_a["rev"]},
        )
        self.assertEqual(stale.status_code, 409)

        # Cannot permanently delete before moving to Trash.
        direct_del = self.client.delete(f"/api/v10/projects/{pid_a}")
        self.assertEqual(direct_del.status_code, 409)

        # Cross-site DELETE rejected.
        csrf_del = self.client.delete(
            f"/api/v10/projects/{pid_a}",
            headers={"sec-fetch-site": "cross-site"},
        )
        self.assertEqual(csrf_del.status_code, 403)

        # Truly live job in jobs.active blocks archive and reports alive=True.
        live_event = threading.Event()
        with store.db() as con:
            con.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?)",
                (
                    "job-live",
                    pid_a,
                    "running",
                    store.now(),
                    store.encode(
                        {
                            "id": "job-live",
                            "pid": pid_a,
                            "status": "running",
                            "options": {},
                        }
                    ),
                ),
            )
        jobs.active["job-live"] = ({"id": "job-live", "pid": pid_a}, live_event)
        try:
            items = self.client.get("/api/v10/projects").json()
            entry_a = next(x for x in items if x["id"] == pid_a)
            self.assertEqual(entry_a["running_jobs"], 1)
            self.assertTrue(entry_a["running_job_details"][0]["alive"])

            blocked = self.client.post(f"/api/v10/projects/{pid_a}/archive", json={})
            self.assertEqual(blocked.status_code, 409)

            stopped = self.client.post(f"/api/v10/projects/{pid_a}/jobs/stop", json={})
            self.assertEqual(stopped.status_code, 200)
            self.assertEqual(stopped.json()["live_signaled"], 1)
            self.assertTrue(live_event.is_set())
        finally:
            jobs.active.pop("job-live", None)

        # Orphaned 'running' row left from a crashed/restarted server is reconciled automatically
        # on both project listing and direct project fetch.
        with store.db() as con:
            con.execute(
                "UPDATE jobs SET status='running' WHERE id='job-live'",
            )
        direct_detail = self.client.get(f"/api/v10/projects/{pid_a}").json()
        self.assertEqual(direct_detail["jobs"][0]["status"], "paused")
        with store.db() as con:
            con.execute(
                "UPDATE jobs SET status='running' WHERE id='job-live'",
            )
        items_after = self.client.get("/api/v10/projects").json()
        entry_after = next(x for x in items_after if x["id"] == pid_a)
        self.assertEqual(entry_after["running_jobs"], 0)
        with store.db() as con:
            status_row = con.execute(
                "SELECT status FROM jobs WHERE id='job-live'"
            ).fetchone()[0]
        self.assertEqual(status_row, "paused")

        # Move to Trash hides from active listing and shows in archived listing.
        archived = self.client.post(f"/api/v10/projects/{pid_a}/archive", json={})
        self.assertEqual(archived.status_code, 200, archived.text)
        active_ids = [p["id"] for p in self.client.get("/api/v10/projects").json()]
        trash_ids = [
            p["id"] for p in self.client.get("/api/v10/projects?archived=1").json()
        ]
        self.assertEqual(active_ids, [pid_b])
        self.assertEqual(trash_ids, [pid_a])
        self.assertTrue(
            self.client.get(f"/api/v10/projects/{pid_a}").json()["archived"]
        )

        # Restore brings it back with intact title and history.
        restored = self.client.post(f"/api/v10/projects/{pid_a}/unarchive", json={})
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertFalse(restored.json()["archived"])
        self.assertEqual(restored.json()["title"], "Project Alpha Renamed")
        self.assertIn(
            pid_a, [p["id"] for p in self.client.get("/api/v10/projects").json()]
        )

        # Move back to Trash and delete permanently.
        self.assertEqual(
            self.client.post(f"/api/v10/projects/{pid_a}/archive", json={}).status_code,
            200,
        )
        deleted = self.client.delete(f"/api/v10/projects/{pid_a}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json(), {"id": pid_a, "deleted": True})

        # Verify all tables and attachment dir cleaned for A, untouched for B.
        with store.db() as con:
            for tbl in (
                "revisions",
                "runs",
                "checks",
                "jobs",
                "search_payloads",
                "archived_projects",
            ):
                count_a = con.execute(
                    f"SELECT count(*) FROM {tbl} WHERE pid=?", (pid_a,)
                ).fetchone()[0]
                self.assertEqual(count_a, 0, tbl)
        self.assertFalse(dir_a.exists())
        self.assertTrue(dir_b.exists())
        self.assertEqual(
            [p["id"] for p in self.client.get("/api/v10/projects").json()], [pid_b]
        )

    def test_invalid_project_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            store.delete_permanently("../escape")
        with self.assertRaises(ValueError):
            store.archive("../escape")
        with self.assertRaises(ValueError):
            store.unarchive("bad/id")


if __name__ == "__main__":
    unittest.main()
