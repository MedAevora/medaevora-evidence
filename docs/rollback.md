# Review and rollback

The maintenance workspace did not contain Git history. A private local pre-change snapshot and SHA-256 file were written under .readiness. The snapshot contains the pre-change workspace and stays outside the release candidate. The change manifest under dist records the touched paths and both content hashes when available.

Verify the snapshot SHA-256 and unpack it in a separate private directory. Compare each path against the manifest before restoring it. Revert only reviewed changes and preserve files edited during or after this session. To roll back a future Git-tracked change, use a reviewed revert commit and re-run the tests. Keep the workbench and research storage separate, and back up the research workspace before a migration. This candidate does not modify the SQLite project schema.
