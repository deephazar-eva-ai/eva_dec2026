# Patch Register Design

## Storage

The register is `data/patch_register.json` by default. `DESK_DATA_DIR` selects another directory. The file contains a schema version, next task id, task list, and bounded history.

The same `Register` class is used by the MCP server and dashboard. The agent and UI do not write the file directly.

## Task shape

Each task has an id, title, software, CVE ids, priority, status, owner, due date, source URL, notes, version, and timestamps.

Due dates are IST calendar dates in `YYYY-MM-DD` format. Priority-based defaults are:

| Priority | Default work period |
|---|---|
| Critical | 2 days |
| High | 7 days |
| Medium | 30 days |
| Low | 90 days |

## Concurrency

On Linux and macOS, an advisory lock protects the complete read-change-write transaction. This prevents simultaneous Chrome or CLI processes from losing updates.

Updates also use task versions. An update with an old `expected_version` is refused if another writer changed the task in the meantime.

## Atomic writes

Writes create a temporary file in the same directory, flush and fsync it, and atomically rename it into place. The previous valid file is copied to `patch_register.json.bak` before replacement.

This keeps the old file intact if a write fails or the process stops. It does not make an otherwise damaged file safe to overwrite.

## Corruption handling

The register is size-limited and shape-validated when loaded. Invalid JSON, invalid task fields, duplicate ids, invalid dates, and invalid enum values are reported as damaged-register errors.

A damaged register is never overwritten. The error names the backup when one exists.

## History

Create, update, and delete operations append history events. History is bounded and deletes retain the task id, title, action, time, and supplied reason. Histories are used for visibility, not as the authoritative task state.
