# Migrate to MedAevora Evidence

[简体中文迁移说明](docs/migration.zh-CN.md)

| Surface | Canonical entry | Compatibility |
| --- | --- | --- |
| Distribution | `medaevora-evidence` | The previous distribution is a separate installed package. Install the candidate in a new environment to avoid file and executable collisions. |
| Python import | `medaevora_evidence` | Standard imports through `metasearch.*` refer to the same module objects. Use the new namespace for paths, resource lookups and new integrations. |
| CLI | `medaevora-evidence studio serve` | `metasearch studio serve` and `python -m metasearch studio serve` forward to the canonical CLI. Historical subcommand names are retained. |
| Configuration | `MEDAEVORA_EVIDENCE_STATE_DIR`, `MEDAEVORA_EVIDENCE_WORKSPACE` | Default state remains `~/.metasearch`, including `studio_config.json`. The legacy default workspace is `~/MetaSearchProjects`. Either can be explicitly overridden. |
| Runtime flags | `MEDAEVORA_EVIDENCE_HOST`, `PORT`, `NO_BROWSER`, `ALLOW_REMOTE`, `ACCESS_TOKEN`, `DOCKER`, `VNC_PORT`, `R_LIB`, `BROWSER_EXECUTABLE` (all with the same prefix) | The corresponding `METASEARCH_*` names remain accepted. External provider keys and internal job protocol variables retain their names. A new native setting takes priority when defined. |
| HTTP | `/studio`, `/api/v10`, bearer token or `X-MedAevora-Evidence-Token` | `/` opens V10. Provider settings moved to `/settings`. Existing API paths, `X-MetaSearch-Token` and existing signed session cookie remain valid. |
| Projects | Existing project directory and `.studio-v10/studio.sqlite` | Schema, protocol keys, terminology in saved columns, job records, files and analysis revisions are preserved. |
| Compose | Service `evidence` with a locally built image | Existing bind mounts `./data/metasearch` and `./data/projects` are unchanged. Previous token and R build variable names still work. Stop the previous service using its Compose configuration before binding the same host port. |

Run `medaevora-evidence studio paths` to inspect the resolved state file and workspace without creating directories or printing credentials. Before switching versions, stop all workers and privately copy the full state and project folders, including database sidecar files and attachments. Copy the full Compose data directories when applicable. Test startup and open a project on copies first. Point both versions at separate copies until you validate compatibility.

To roll back, stop the new version and launch the pre-migration candidate in its original environment against the pre-migration backup. Preserve the newer data separately for review. No automatic downgrade or destructive schema operation is required. The older deployment checksum tools apply to their own historical release manifests. Use the new review ZIP checksum and manifest for this candidate.
