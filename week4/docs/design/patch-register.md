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

## Limits

| What | Limit |
|---|---|
| Tasks in the register | 500 |
| CVE ids per task | 20 |
| Notes per task | 50 |
| History events | 300; the oldest are removed first |
| A new due date | From today to two years ahead |

A task that is already overdue can still be changed without choosing a new date.

## Duplicates

A new task is refused if the register has an unfinished task for the same software with the same title or a shared CVE id. The error names that task, so that it can be updated instead.

## Concurrency

On Linux and macOS, an advisory lock protects the complete read-change-write transaction. This prevents simultaneous Chrome or CLI processes from losing updates. A program waits about 5 seconds for the lock; then nothing is changed and the error says to try once more. On Windows there is no lock between programs.

Updates also use task versions. An update with an old `expected_version` is refused if another writer changed the task in the meantime.

## Atomic writes

Writes create a temporary file in the same directory, flush and fsync it, and atomically rename it into place. The previous valid file is copied to `patch_register.json.bak` before replacement.

This keeps the old file intact if a write fails or the process stops. It does not make an otherwise damaged file safe to overwrite.

## Corruption handling

The register is size-limited and shape-validated when loaded. Invalid JSON, invalid task fields, duplicate ids, invalid dates, and invalid enum values are reported as damaged-register errors.

A damaged register is never overwritten. The error names the backup when one exists.

## History

Create, update, and delete operations append history events. History keeps the last 300 events. Deletes retain the task id, title, action, time, and supplied reason. Histories are used for visibility, not as the authoritative task state.
