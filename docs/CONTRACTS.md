# Command and event contracts

This document describes command, storage, and integration contracts.

## Command envelope

The synthetic example is [module-create.command.json](../examples/module-create.command.json). JSON uses UTF-8, snake_case keys, UUID strings and timezone-aware ISO 8601 timestamps.

| Field | Meaning |
| --- | --- |
| `schema_version` | Integer `1`; unsupported versions are rejected |
| `command_id` | Caller-generated UUID, also the idempotency key within one database |
| `command_type` | Registered name, e.g. `module.create`; unknown names are rejected |
| `issued_at` | Time the caller formed the request, with explicit offset; not proof of activity time |
| `provenance` | `channel`, `client_id`, `actor`, optional `source_ref`; source claims are not authenticated identities |
| `payload` | Strict, command-specific object; no unknown fields |

Provenance channels are `cli`, `file`, `agent`, `manual`. These describe actual origin, not assumed capabilities. An adapter must not claim to be a human when acting independently. No bearer tokens, hidden prompts or full conversation history belong in provenance.

`module.create` payload: `name` (nonblank string, at most 120 characters), `parent_id` (UUID or null). The service assigns the module UUID, active state and creation time. Unicode names are supported. The input does not specify arbitrary database paths; CLI configuration controls the store.

The fixture's fixed UUID is only for a reproducible smoke test; new logical requests must receive new IDs. Never derive deduplication identity from a task title or module name.

## Responses and errors

Successful mutations return `schema_version`, `command_id`, `status: "ok"`, `recorded_at` and a typed `result` (M1: the created module). Retrying returns that original response, including original IDs and timestamps. Read queries return a versioned `result` without a fabricated command receipt.

Errors return `schema_version`, a command ID when parsable, `status: "error"`, and `error: {code, message, retryable}`. Do not echo a full input record or a traceback by default. Required v1 codes: `VALIDATION_ERROR`, `UNSUPPORTED_VERSION`, `UNKNOWN_COMMAND`, `NOT_FOUND`, `CONFLICT`, `STORAGE_BUSY`, `STORAGE_ERROR`. Database initialization/schema errors may add precise codes with documentation and tests.

CLI: exit 0 for success, 2 for input/version/command errors, 3 for missing/conflicting resources, 4 for storage errors. In JSON mode, stdout contains one JSON response (including failures), stderr contains only optional redacted diagnostics, and there is no color/progress decoration. Human mode presents a concise result and actionable errors. argparse errors must be mapped into the same documented JSON error behavior when JSON mode is selected.

M1 adds `DATABASE_NOT_INITIALIZED` and `UNSUPPORTED_DATABASE` (exit 4). Module lists are ordered by UTC creation time then UUID and include `id`, `parent_id`, `name`, `state`, and `created_at`. Input timestamps are normalized to UTC for the fingerprint; stored timestamps are UTC. `db init` prints the resolved database path to stderr before initialization, including in JSON mode.

## M2 module commands and queries

Envelope version remains **1**. All payloads reject unknown fields. All mutations, including CLI shortcuts, use the same `parse` → `service.submit` transaction/receipt boundary.

| Command | Payload | Successful `result` |
| --- | --- | --- |
| `module.create` | `name`, `parent_id` (UUID or null), unchanged from M1 | Module with own state |
| `module.rename` | `module_id`, `name` | Updated module with same ID/creation time |
| `module.move` | `module_id`, `parent_id` (UUID or null for root) | Updated module with same ID/creation time |
| `module.disable` / `module.enable` | `module_id` | Module with own state disabled / active |
| `module.archive` / `module.restore` | `module_id` | Module with own state archived / active |
| `module.configure` | `module_id`, `config` (full snapshot below) | `module_id`, `revision`, `config`, `created_at` |

Module mutation results retain the five M1 fields (`id`, `parent_id`, `name`, `state`, `created_at`). Saved M1 responses/fingerprints are preserved exactly; retries are checked before lifecycle rules. Same command ID with changed input is `CONFLICT`. A new command ID is a new operation: configuring even identical content creates a revision; setting an already matching lifecycle state succeeds with a receipt and no state change.

Lifecycle operations affect only the target's own state. `archive` accepts active/disabled/archived; `restore` accepts archived/active and sets active. `enable`/`disable` reject archived modules (restore first); `restore` rejects disabled modules (enable instead). Restoring does not remember a previously disabled state of the target itself, and never rewrites descendants. Management of a node's name/config/own state is allowed under inactive ancestors. No hard delete exists.

Effective state examines self and all current ancestors: any archived → archived; otherwise any disabled → disabled; otherwise active. Creating a child or choosing a move target parent requires effective active. Self/descendant moves, including inactive descendants, are `CONFLICT`; absent modules/parents are `NOT_FOUND`. Moving an inactive source to an active parent or root is allowed and retains its own state/configuration. M3 admission uses the same `domain.require_active` guard.

Read-only queries (no receipts):

- `module list`: effective-active modules, ordered as in M1; `--include-inactive` includes the entire tree. Adds `effective_state` and `config_revision` (0 means never configured). `state` is always the own state. These fields describe the current tree, not a historical snapshot.
- `module config-history MODULE_ID`: all immutable configuration revisions in ascending order, including for disabled/archived modules. Returns an empty list when never configured; missing module is `NOT_FOUND`. The last revision is current. Child configuration is independent and never inherited.

## M2 configuration format

See the data-only [synthetic configuration](../examples/module-config.synthetic.json), usable with `module configure MODULE_ID FILE`. Configuration version (`schema_version: 1`), module-local revision number and SQLite database version are separate. Omitted lists become empty and omitted task defaults become null; each configure command replaces the full current snapshot, never patches it. Old snapshots remain readable even if definitions are removed or change type.

| Configuration field | Contract |
| --- | --- |
| `schema_version` | Integer 1; default 1; bool/other versions rejected |
| `event_types` | List of `{id, name, fields}`; `id` is caller-supplied stable UUID, name nonblank ≤120 characters |
| Event `fields` | List of `{name, value_type, required}`; field names unique per event; `required` is a strict boolean; absent list means no fields |
| `metrics` | List of `{id, name, value_type, unit, aggregation, min_value?, max_value?}`; ID/name as above |
| `task_defaults` | null or `{title_hint?, planned_duration_minutes?}`; both fields nullable; title nonblank ≤120 characters, duration a positive strict integer in minutes |

Event field names also use the nonblank ≤120-character rule. Primitive `value_type` is exactly `number`, `integer`, `boolean` or `text`. All definition IDs must be unique within a snapshot (including across event/metric lists). Carry the same UUID when editing the same definition; rename does not change its identity. Definitions are interpreted together with their module and configuration revision; no automatic cross-revision combination is promised.

Numeric metrics (`number`/`integer`) allow `sum`, `mean`, `min`, `max`, `count`, `last`, `none`. Boolean/text metrics allow only `count`, `last`, `none`; boolean ratios are unsupported. `unit` must explicitly be null or a nonblank string ≤40 characters for numeric metrics; units are user-defined, with no conversion or unit registry. Boolean/text require null unit and no numeric bounds. Numeric bounds default to null, must be finite JSON numbers, reject booleans/strings, and obey min ≤ max. Integer bounds must be mathematically integral (1.0 is accepted); task duration remains a strict JSON integer.

Unknown fields are rejected recursively, including expressions, scripts, arbitrary schemas and executable task templates. Text is stored as literal data; no code, SQL, template, network fetch, event capture or task creation is executed. Invalid configuration returns `VALIDATION_ERROR` without a revision or receipt. Configuration defaults do not imply recurrence, due times or automatic tasks.

## SQLite compatibility

`db init` explicitly initializes a fresh store or migrates schema **1 → 2 → 3 → 4 → 5** in one transaction. Ordinary reads/writes of older stores ask for `db init` without migrating. Schema 2 preserves modules/hierarchy/timestamps/receipts, replaces the active-only state constraint, and adds `module_config_revisions`. Schema 3 adds append-only `activity_revisions` / `metric_revisions` with positive revision/predecessor checks, configuration foreign keys and same-module activity-revision links. Schemas 4/5 add the M4/M5 tables described below. Full validated record JSON is stored alongside indexed identity/module/revision/time/reference columns; definitions remain in immutable configuration snapshots. No old receipt or fingerprint is rewritten. Repeated initialization preserves data. A newer schema is refused. Tests use frozen populated M1/M2/M3/M4 synthetic fixtures, including rollback during each migration.

## Idempotency and transaction boundary

1. Parse strict JSON: reject duplicate object keys, unknown fields, invalid IDs/times, non-finite numbers and unsupported versions. Validate externally supplied data once at entry; domain invariants remain in the domain/service.
2. Normalize the validated request using sorted object keys, compact UTF-8 JSON, no NaN/Infinity, and normalized timestamps (M3 occurrence offsets remain meaningful source metadata). Include version, command type, issued time, provenance and payload in the fingerprint; exclude `command_id` itself. The same envelope after harmless whitespace/key-order changes yields the same fingerprint. M4 task creation preserves omission of title/duration in the fingerprint because omission selects defaults whereas explicit null duration suppresses them; M1–M3 normalization is unchanged.
3. Within a write transaction, check the unique `command_id`. If the fingerprint matches, return the saved response **before rechecking current module lifecycle rules**. If it differs, return `CONFLICT` without changes.
4. For a new command, validate current business state, apply the mutation and store the successful response atomically. A failure rolls back both writes. A unique key plus the transaction protects ordinary concurrent retries.

The caller must keep the full original envelope for retries; regenerating `issued_at` or changing provenance with the same ID is a different request and conflicts. Validation errors do not consume an ID. A timeout after commit can safely be retried. This is deduplication in one local database, not a distributed delivery guarantee. Import/export preservation of receipts is covered in M6.

## M3 records and corrections

All four commands use envelope version 1 and the existing `parse` → `service.submit` transaction/receipt boundary. M3 requires nonblank provenance actor/client ID and a nonblank source reference when nonnull; old M1/M2 normalization remains unchanged. No separate write API or source fetching exists.

| Command | Payload |
| --- | --- |
| `activity.record` | `module_id`, `event_type_id`, `definition_revision`, common content below, `fields` object, nullable `completion_status` |
| `metric.record` | `module_id`, `metric_id`, `definition_revision`, common content below, `value`, explicit `unit` (nullable), optional `event_id` + `event_revision` |
| `activity.correct` | `event_id`, `expected_revision`, `reason`, full replacement common content, `fields`, nullable `completion_status` |
| `metric.correct` | `observation_id`, `expected_revision`, `reason`, full replacement common content, `value`, explicit `unit`, optional `event_id` + `event_revision` |

Common content: required `occurred_at` (offset timestamp or explicit null), optional `source_timezone` (nonblank label/offset or null), required `evidence_status` and optional `confirmation` / `verification`. Recording time is assigned locally, separately from occurrence and issued times. Occurrence timestamps are stored in UTC; `occurred_offset` retains the input offset and `source_timezone` retains the supplied label without resolving or inferring it. Unknown occurrence time stays null, including its offset. Evidence timestamps normalize to UTC. Changing an occurrence offset/source label is meaningful input for idempotency and correction comparison.

Each successful result is the saved record: `schema_version: 1`, stable `event_id` / `observation_id`, `revision` (starts at 1), `previous_revision` (null then predecessor), fixed module/definition ID and `definition_revision`, content, provenance copied from this command, `command_id`, `recorded_at`, and `correction_reason` (null on creation). Activity `completion_status` defaults to null (not applicable); explicitly supplying `unknown`, `complete`, `partial` or `incomplete` declares completion applicable to that activity. Metrics have no completion/workflow field. `confirmed + incomplete` is valid and does not create a task or imply failure.

Definition selection is always explicit: a positive strict integer `definition_revision` must exist **in that module** and contain the matching event/metric UUID in the correct definition list. Never select latest silently, inherit, reinterpret old records or substitute another module's definition. Recording against a retained older revision is allowed. Corrections retain the original module, definition ID and definition revision, even if the current configuration removed or changed that definition.

Event fields reject undeclared keys, missing required fields, nulls and incorrect primitive types; optional fields may be omitted. Metric units must match exactly (including null), bounds are inclusive, and numeric values must be finite. `number` accepts JSON integers/floats excluding bool, `integer` accepts JSON integers only, `boolean` only booleans and `text` only strings; no coercion, truncation or unit conversion. Empty text is a valid primitive value.

An observation's event link is either both null or a stable event ID plus positive revision referring to an existing activity in the **same module**. The link pins that activity revision; correcting an event does not silently retarget existing observations. No matching event definition/config revision is required for the two independent definitions. Link changes require an observation correction.

Evidence rules (all actors/references/statements are nonblank literal strings):

- `unknown`: no confirmation or verification; provenance still records who submitted the claim.
- `unverified`: requires a nonblank command `provenance.source_ref`; no confirmation or verification.
- `confirmed`: requires `confirmation: {actor, confirmed_at, statement?, reference?}`, with at least a statement or reference representing explicit user confirmation; no verification.
- `verified`: requires `verification: {actor, verified_at, reference, content_revision}`, with positive integer `content_revision` equal to the resulting record revision; optional explicit confirmation is permitted. A bare status or reference alone is insufficient.

These fields preserve supplied assertions, not authenticated identities or independent attestation. An agent may relay explicit user confirmation or supplied verification metadata; it must not invent either. References are never fetched. All nested unknown fields, blank metadata and naive timestamps are rejected.

Corrections append an immutable revision under the same stable ID. `expected_revision` must equal the current latest revision, otherwise `CONFLICT`; missing IDs are `NOT_FOUND`. Full content/evidence replacement is required: no implicit copying of old confirmation, verification or sources. Every correction requires a nonblank `reason` and a nonblank command `provenance.source_ref`. Module/definition identity cannot be changed through correction; record a separate entity for another definition. Both recording and correction require self and every current ancestor active; inactive history remains queryable.

If fact content changes (fields/value/unit, event link, occurrence time/offset/source timezone, or activity completion), a correction with `verified` is rejected. Submit it with explicit unknown/unverified/confirmed evidence; prior verification remains only on the immutable old revision. Later explicit re-verification uses a further correction with identical fact content and verification metadata tied to its new revision. Metadata-only revisions still require full payload, reason and source. No evidence is promoted automatically. Retrying any successful command returns its original receipt before current lifecycle/latest-revision checks.

Read-only queries: `activity list` / `metric list` return latest revisions by default, including inactive modules; `--history` includes all revisions. Optional exact `--module-id`, `--definition-id`, and `--event-id` (activities) / `--observation-id` (metrics) filters intersect; there is no subtree or time-window aggregation. Invalid UUIDs fail; a missing explicitly filtered module/record is `NOT_FOUND`, a nonmatching definition filter yields an empty list. Deterministic order is `recorded_at`, stable ID, revision. JSON query responses use the existing versioned `result` list without receipts.

## M4 tasks and milestones

Envelope version remains 1. Only `submit` writes these entities, through the existing strict parse/service/atomic receipt boundary. M3 evidence metadata, nonblank provenance, source requirements and assertion limits apply unchanged; M4 has no occurrence time. Activities/metrics never update tasks or milestones.

| Command | Payload |
| --- | --- |
| `task.create` | `module_id`, optional `title`, nullable `due_at` (default null), nullable positive strict integer `planned_duration_minutes` (default null), nullable positive strict integer `defaults_revision` (default null), workflow/completion and evidence below |
| `task.update` | `task_id`, positive strict integer `expected_revision`, nonblank `reason`, full replacement `title`, `due_at`, `planned_duration_minutes`, workflow/completion and evidence |
| `milestone.create` | `module_id`, `title`, nullable `due_at` (default null), `task_ids` (default empty), workflow/completion and evidence |
| `milestone.update` | `milestone_id`, positive strict integer `expected_revision`, nonblank `reason`, full replacement `title`, `due_at`, `task_ids`, workflow/completion and evidence |

Titles are nonblank literal strings of at most 120 characters. Due times require an explicit offset and normalize to UTC; null means no deadline, never inferred from another timestamp. Milestones use the same explicit workflow/completion axes as tasks. Creation defaults to `workflow_status: todo`, `completion_status: unknown`; updates require both fields and never infer feedback. `completion_status` cannot be null. All commands require `evidence_status`; optional confirmation/verification obey M3 rules.

| Workflow | Permitted completion feedback |
| --- | --- |
| `todo` | `unknown`, `incomplete` |
| `in_progress` | `unknown`, `incomplete` |
| `done` | `complete` only |
| `cancelled` | `unknown`, `incomplete` |

Any transition between legal pairs is explicitly permitted, including reopening done/cancelled. A caller must supply the resulting legal pair in one update; neither field silently changes the other. No feedback stays unknown; explicit incomplete stays incomplete unless explicitly replaced. Cancelled never implies failure or incomplete. Evidence is independent: e.g. confirmed + incomplete and unknown evidence + done/complete are valid. Full snapshot updates deliberately require explicit feedback again, avoiding accidental resets from patch defaults.

Task defaults are opt-in: `defaults_revision` selects an existing configuration revision **of the task's own module**, including retained older revisions. Null/omission selects none; latest/parent configuration is never silently selected. Selected configuration must contain nonnull `task_defaults`. Omitted title/duration use that snapshot's values; explicit values override them, explicit null duration suppresses a default. Explicit null title is rejected, and the resolved title must be nonnull. Without defaults, title is required. The task records resolved values and the selected `defaults_revision`; updates cannot change this creation provenance. Configuring or changing defaults never creates tasks or rewrites existing ones. No recurrence exists.

Milestone `task_ids` is the complete set of stable task identities, with strict UUIDs and no duplicates; input order is immaterial and normalized by UUID. Tasks must exist in the same module (missing → NOT_FOUND, wrong module → CONFLICT). Empty clears links. A task may belong to several milestones; no implicit subtree/cross-module links, deletion or task-to-task links. Links reference stable identities, not pinned workflow revisions: later task updates preserve membership but never change any milestone revision/state/evidence. Milestone reads return IDs, not derived completion. Linking, unlinking, completing linked tasks, and recording activities/metrics never complete a milestone. Only an explicit legal milestone update can do so.

Every new M4 revision requires the shared effective-active guard on self and all current ancestors. This includes create, content/deadline/workflow updates, cancellation, feedback/evidence updates, and link additions/removals. Restore/enable the module/ancestor first. Linked tasks share the module, so share admission state. Retrying successful envelopes returns original receipts before lifecycle/revision checks. All historical revisions/links remain queryable while inactive.

Results contain `schema_version: 1`, stable `task_id` / `milestone_id`, fixed `module_id`, `revision`, `previous_revision`, full resolved content, evidence, command provenance/ID, immutable `created_at`, per-revision `recorded_at`, and `update_reason` (null at creation). Tasks also retain creation `defaults_revision`. Updates append revisions; `expected_revision` must equal latest or return CONFLICT. Every update requires nonblank provenance `source_ref` and reason, and full explicit evidence replacement; old confirmation/verification is retained only in history. Changed title, deadline, duration, workflow, completion or link set rejects verified evidence. Later unchanged-content re-verification must provide new metadata with `content_revision` equal to the resulting revision. No confirmation is guessed, no reference is fetched, and no verification is silently carried over.

Queries: `task list` / `milestone list`, optional exact `--module-id`, `--task-id` / `--milestone-id`, `--history`. Latest by default, all revisions with history, including inactive modules. Filters intersect; explicit missing module/entity → NOT_FOUND. Deterministic order: recorded_at, stable ID, revision. Reads return the existing versioned result list and write no receipts.

Schema 4 adds task identities, task/milestone immutable revisions and per-milestone-revision task links. Foreign keys enforce same-module links; CHECK constraints enforce predecessor and workflow/completion pairs. `db init` explicitly upgrades 1 → 2 → 3 → 4 in one transaction, preserving old modules/configurations/activities/metrics/revision relations/receipts and fingerprints. Ordinary reads/writes do not migrate. Migration DDL/data/version and every M4 business/link/receipt write roll back together on failure. All migration and application acceptance uses temporary synthetic stores only.

## M5 flexible sessions and independent outcomes

Specified before implementation on 2026-11-17. Envelope version stays 1; every write uses `submit`, strict nested validation, `BEGIN IMMEDIATE` and an atomic original-response receipt. No new write shortcut. All M3 evidence/provenance rules apply. No identity authentication, inferred feedback, reference fetching or automatic task/milestone updates.

| Command | Payload |
| --- | --- |
| `session.start` | `module_id`, `title`, `action_at`, optional `source_timezone`, nullable `task_id` and positive strict integer `planned_duration_minutes` (both default null), explicit evidence |
| `session.pause/resume/end/cancel` | `session_id`, `expected_revision`, `reason`, `action_at`, optional `source_timezone`, explicit replacement evidence |
| `session.record` | Explicit retrospective entry: start fields except `action_at` is terminal time, plus `workflow_status` (`ended` or `cancelled`) and nonempty closed `intervals` |
| `session.update` | Metadata only: `session_id`, `expected_revision`, `reason`, full `title`, nullable `task_id`, nullable `planned_duration_minutes`, explicit replacement evidence; no time/state fields |
| `session.correct` | Terminal time facts only: `session_id`, `expected_revision`, `reason`, full closed `intervals`, terminal `action_at`, optional `source_timezone`, explicit replacement evidence; metadata/workflow stay fixed |
| `outcome.record` | `module_id`, nonblank `statement`, optional completion (default `unknown`), explicit evidence, optional paired revision links below |
| `outcome.correct` | `outcome_id`, `expected_revision`, `reason`, full `statement`, explicit `completion_status`, all six nullable link fields, explicit replacement evidence |

Titles use the existing nonblank ≤120 rule. Statements are literal nonblank strings. All revision commands require positive strict integer latest `expected_revision`, nonblank `reason` and provenance `source_ref`; stale revision → CONFLICT. Evidence is required on every command, never copied implicitly. Unknown feedback stays unknown; explicit incomplete stays incomplete. Outcomes have no workflow, and sessions have no completion field. `confirmed + incomplete` outcomes are valid. End/cancel/linking do not create outcomes or change any intention/feedback.

### Time and transitions

`issued_at` is request creation time; local service `now()` supplies only `recorded_at`/immutable `created_at`. Every action/retrospective boundary is a caller-supplied ISO calendar timestamp with explicit offset and a representable UTC instant; numeric epoch strings, second/fractional-second offsets and UTC-overflowing endpoints reject during boundary validation. M5 reuses the existing JSON datetime parser after the calendar-spelling check; no old command time normalization changes. No default to issued/recorded/current time. UTC instants determine order and exact integer `closed_duration_microseconds`. Preserve each supplied offset and optional literal timezone label; labels are not resolved. Future times are accepted as explicit assertions, not inferred observations.

An input closed interval is `{start_at, end_at, start_timezone?, end_timezone?}`; both instants are required and offset-aware. Stored endpoints are `{at: UTC, offset, source_timezone}` under `start`/`end`. Intervals must be supplied in chronological order, each end ≥ start, and previous end ≤ next start. Touching and zero-duration intervals are allowed (including immediate pause/end/cancel); negative duration, missing/null endpoints, reversed order and overlap within one session reject. Different sessions may overlap historically, including retrospective entries while another session runs; durations represent recorded effort, not deduplicated occupied wall time.

| Current | Command | Next | Intervals |
| --- | --- | --- | --- |
| absent | start | running | Open first interval at action time |
| running | pause | paused | Close last interval |
| paused | resume | running | Append open interval |
| running | end/cancel | ended/cancelled | Close last interval; retain all effort |
| paused | end/cancel | ended/cancelled | Retain intervals unchanged; pause-to-terminal time excluded |
| absent | record | ended/cancelled | Explicit closed intervals only |

Every other transition conflicts, including new-ID repeated pause/end/cancel and reopening terminal sessions. Original-ID retry returns its original receipt. Action times cannot precede the previous action, including paused terminal actions; retrospective/correct terminal time cannot precede the last interval end. Exactly running has exactly one open final interval. Paused/terminal sessions have only closed intervals. Cancel retains effort and means cancellation only, never failure.

At most one current running session per store, across all modules. Start **and resume** check inside the write transaction; conflict identifies the running session and asks the caller to explicitly pause/end/cancel it. No implicit stop. The database additionally enforces one running identity via a partial unique index. Pause/end/cancel release the slot. Disabling/archiving a module or ancestor never changes sessions. Existing sessions may pause/end/cancel even when inactive: this narrowly scoped closing exception permits cleanup and slot release. Start, retrospective entry, resume, session metadata/time corrections, outcome record/correct and association changes require effective active. Inactive outcomes must wait for enable/restore to be corrected. Historical queries and original receipt retries always remain available.

Restart preserves state and intervals exactly: no inferred break, elapsed time, auto-ending or synthesized interval. Queries return stored open `end: null`, `has_open_interval: true`, and the sum of **closed** intervals only; no provisional ticking value is calculated in M5. Metadata updates preserve all intervals, last action and observed duration byte-for-byte. Time correction is explicit, only for ended/cancelled sessions, retains workflow and metadata, and appends history without occupying a running slot.

### Links, revisions and evidence

Session `task_id` references a stable same-module task identity (any workflow, including done/cancelled); later task changes do not rewrite sessions. An outcome may independently link at most one task, one session and one milestone using pairs `task_id/task_revision`, `session_id/session_revision`, `milestone_id/milestone_revision`. Both members must be null or both supplied, with positive strict integer revisions. Record defaults all to null; correction requires all six explicitly (null clears). Links pin exact retained revisions, any workflow/state including running, ended, done or cancelled. Missing target/revision → NOT_FOUND; another module → CONFLICT. No subtree links, implicit latest, automatic backlinks or completion inference. Module cannot be changed by correction. Composite foreign keys enforce module/revision identity.

Sessions and outcomes append immutable full snapshots with stable ID, module, revision, predecessor, command/provenance, created/recorded times, evidence and `update_reason`/`correction_reason`. Sessions also expose title, task, plan, workflow, intervals, last_action endpoint, closed duration and open flag. Outcomes expose statement, completion and all link fields. A revision replaces evidence explicitly; prior evidence stays in history. Changed session metadata/state/time or outcome statement/completion/links rejects verified evidence. A later unchanged-content update/correction may explicitly re-verify, bound to its resulting revision. No verification is automatically retained on evolving time facts.

Queries: `session list` / `outcome list`, exact optional `--module-id`, `--session-id` / `--outcome-id`, `--history`. Latest by default, deterministic recorded_at/ID/revision order, filters intersect, explicit missing module/entity → NOT_FOUND. Inactive history is included; reads create no receipts or ticking values.

Schema 5 adds session identities/current workflow, immutable session revisions, ordered per-revision interval rows, immutable outcome revisions and per-revision pinned outcome links. Explicit `db init` upgrades 1 → 2 → 3 → 4 → 5 atomically; ordinary reads/writes never migrate. Old rows, revision/link relationships and fingerprints/receipts remain unchanged. Failed business, interval, link, receipt or migration writes roll back all effects including running-slot changes. Acceptance uses temporary populated frozen schema 1/2/3/4 synthetic fixtures and deterministic clocks only.

## M6 local snapshot exchange (format 1)

Specified before implementation on 2026-11-17. Snapshot exchange is an explicit local service operation, separate from fresh business commands. It restores supplied identities/facts without calling `submit`/`apply_command`, generating UUIDs, changing evidence, applying active admission to historical facts, or creating an import receipt. Ordinary future commands retain all M1–M5 admission and idempotency rules. Database schema remains 5; explicit `db init` is required before import, including into a fresh destination.

### CLI and results

```text
life-os [--json] exchange export DEST [--module-id UUID] [--subtree] [--replace]
life-os [--json] exchange import SOURCE [--dry-run]
```

`LIFE_OS_DATA_DIR` selects the database as before. SOURCE/DEST are explicit local file paths, never URLs or stdin/stdout. No destination is inferred; its parent directory must already exist. `--subtree` requires `--module-id`. Without a module filter this is a **full backup**. With it this is a **scope export**: include all configurations and all M1–M5 facts/history/identities/intervals/links belonging to that module, optionally its current descendants. Include their ancestor module rows up to roots as dependency metadata, but no ancestor facts/configurations unless that ancestor was selected. All revisions, configuration history, stable-task links, pinned revision links and predecessors within selected modules are retained. Same-module associations make this closure complete without silently clearing links. All states, including inactive history and running open intervals, are preserved. Scope exports contain **zero receipts**, even when every module happens to be selected; full backups contain every receipt.

Success uses `{schema_version: 1, status: "ok", result: ...}`. Export result: `{destination, kind, counts, sha256}`. Import result: `{dry_run, applicable, counts: {TABLE: {insert, noop}}, issues, truncated}`. A valid dry-run returns `applicable: true`; a rejected dry-run returns `applicable: false` and at most **20** issues `{code, table?, message}` without values, IDs, source text or tracebacks. Actual import validation/conflict raises the existing redacted error envelope and writes nothing. CLI returns 3 for a rejected dry-run; normal success is 0, validation/version is 2, conflicts/missing paths are 3 and storage failure is 4. Reports may stop at the first failing validation phase; they are not exhaustive audits. No durable import journal or command ID is created.

### UTF-8 JSONL bundle

One plain file, no archive, executable configuration, external attachment or external path references. Blank lines are invalid. First line is exactly `{manifest: {...}}` with these required fields (unknown fields reject):

- `format_version`: strict integer `1`, independent from command/database versions.
- `store_schema_version`: strict integer `5`; other versions reject, with no implicit migration.
- `kind`: `full` or `scope`.
- `created_at`: offset-aware UTC recording time of export (not occurrence time).
- `scope`: exactly `{module_id: null, subtree: false}` for full, or `{module_id: UUID, subtree: boolean}` for scope.
- `counts`: object containing every table below, including zero counts, with nonnegative strict integers.
- `sha256`: lowercase hexadecimal SHA-256 of canonical body lines, each followed by LF. This detects damage, not authenticity or encryption.

Each remaining line is exactly `{table: TABLE, row: {...}}`. TABLE and row columns are fixed by format 1, matching these schema-5 tables: `modules`, `module_config_revisions`, `activity_revisions`, `metric_revisions`, `tasks`, `task_revisions`, `milestone_revisions`, `milestone_task_links`, `sessions`, `session_revisions`, `session_intervals`, `outcome_revisions`, `outcome_links`, `receipts`. No SQL, table definitions, arbitrary table/column names or migrations are accepted. `config`, `record` and receipt `response` columns are JSON objects, not JSON-encoded strings; other columns retain their existing scalar types/nulls. Every column is required. Export orders tables as listed here and rows by primary key. Import accepts any line order, validates digest/counts and rejects duplicate primary keys even for identical rows.

| Table | Primary key | Required row columns (`?` means nullable, never omitted) |
| --- | --- | --- |
| modules | id | id, parent_id?, name, state, created_at |
| module_config_revisions | module_id, revision | module_id, revision, config, created_at |
| activity_revisions | event_id, revision | event_id, revision, previous_revision?, module_id, definition_revision, record, recorded_at |
| metric_revisions | observation_id, revision | observation_id, revision, previous_revision?, module_id, definition_revision, event_id?, event_revision?, record, recorded_at |
| tasks | task_id | task_id, module_id |
| task_revisions | task_id, revision | task_id, revision, previous_revision?, module_id, workflow_status, completion_status, defaults_revision?, record, recorded_at |
| milestone_revisions | milestone_id, revision | milestone_id, revision, previous_revision?, module_id, workflow_status, completion_status, record, recorded_at |
| milestone_task_links | milestone_id, revision, task_id | milestone_id, revision, module_id, task_id |
| sessions | session_id | session_id, module_id, workflow_status |
| session_revisions | session_id, revision | session_id, revision, previous_revision?, module_id, task_id?, workflow_status, record, recorded_at |
| session_intervals | session_id, revision, position | session_id, revision, position, start_at, end_at?, record |
| outcome_revisions | outcome_id, revision | outcome_id, revision, previous_revision?, module_id, completion_status, record, recorded_at |
| outcome_links | outcome_id, revision | outcome_id, revision, module_id, task_id?, task_revision?, session_id?, session_revision?, milestone_id?, milestone_revision? |
| receipts | command_id | command_id, fingerprint, response, recorded_at |

All IDs are canonical UUID strings; revisions are positive strict integers, interval positions are nonnegative strict integers starting at zero without gaps. `record`/`config` use the full stored fields already defined in M2–M5 above, including explicit null/default fields and full nested evidence/time objects. Interval `record` is exactly `{start: {at, offset, source_timezone}, end: null | {at, offset, source_timezone}}`. Receipt `response` is exactly the original success envelope defined above. Stored UTC strings and original offsets remain unchanged.

Canonical JSON uses UTF-8, sorted object keys, compact separators, no NaN/infinity, and preserves array order and scalar types (`true`, `1`, `1.0` differ). Object key order/whitespace are immaterial. UUIDs/times use existing stored canonical representations; imports must not silently coerce types or normalize changed facts. Duplicate JSON keys, unknown fields, nonfinite numbers, malformed types and unsupported versions reject. Evidence-change validation preserves the existing service's content equality (including equal integer/float values under number definitions); this is separate from type-sensitive same-key conflict comparison.

### Validation, conflicts and atomicity

Validate the complete standalone bundle before opening a destination write transaction. Reuse the existing strict Pydantic content/configuration types and domain validators; additionally check stored-record metadata, UTC/offset pairs, revision continuity/fixed identity, evidence binding and changed-content rules, legal session states/transitions/time corrections, module-tree acyclicity, definition/type/unit/default references, all same-module relationships, and exact agreement of JSON with indexed columns/identity status/interval rows/link sets. No fetching or evaluation of literal references occurs. Missing parents, predecessors, configurations, identities or pinned revisions reject even if the target happens to contain them: every bundle is independently closed.

Full receipts retain original fingerprint/response/recorded time. Fingerprints must be lowercase 64-character hex, but cannot be recomputed without the original request (which M1–M5 did not store). Validate response shape/version/command ID/time, referenced module/configuration/immutable revision and original revision result; mutable module responses may retain historical name/state/parent. Receipt completeness cannot be reconstructed from module/configuration rows alone. Import preserves supplied compatible receipts and never fabricates missing ones; it provides structural integrity, not source authenticity.

The conflict key is each table's primary key; stable entity module/definition/creation/default identity is also invariant across revisions. Same key and identical canonical row is a no-op; any different content is `CONFLICT`. No replacement/update/last-write-wins, partial import, rebase, automatic merge or implicit session action. A later snapshot of a changed mutable module/session identity therefore conflicts with an older nonempty target; use an explicitly initialized empty store for full restore. Unioning two individually valid snapshots must also satisfy every invariant, particularly **at most one current running session across the store**. Import never pauses/ends a session, guesses elapsed time, or changes tasks/milestones.

Actual import uses one `BEGIN IMMEDIATE`, reads the target consistently, checks all conflicts and validates the merged candidate in an isolated in-memory store **before** inserting any target row. All new business, interval, link and receipt rows commit together; any failure rolls everything back. Dry-run opens the destination read-only, performs the same merged validation, and never initializes/migrates/writes the target or creates destination directories/receipts. A successful dry-run does not reserve the target; actual import rechecks it.

Export reads one consistent read-only database snapshot and validates it. Existing destination defaults to `CONFLICT`; `--replace` explicitly permits replacement of that file. Database/sidecar paths and symlink destinations are refused even with replacement. Serialize into a temporary sibling, flush/fsync/close before atomic publication (no-clobber link for new files, `os.replace` for opt-in replacement). Serialization/write/flush/publication failure retains an old destination or leaves a new destination absent. Temporary siblings are removed on normal success/failure; if the OS denies cleanup a `.life-os-exchange-*.tmp` may remain, without masking a prior error or turning successful publication into a reported failure. No partially written final file is exposed. Atomic visibility on the local filesystem is covered; power-loss durability of directory metadata, encryption, remote filesystems and authenticity are not promised. Generated files contain personal data and must stay outside Git; tests use only temporary synthetic paths.

## M7 local read-only analytics

Specified before production implementation on 2026-11-17. No schema, command fingerprint, receipt, exchange-format or business-write change. This section implements PRD P07 and its existing record/statistics semantics.

### CLI and shared service

```text
life-os [--json] analytics report [--days 7|30] [--timezone IANA]
    [--as-of ISO_OFFSET_TIME] [--module-id UUID] [--subtree]
    [--evidence unknown|unverified|confirmed|verified ...]
```

`--evidence` is repeatable (one value per flag); selected values form a union. Defaults: days=7, timezone=`LIFE_OS_TIMEZONE` if set, otherwise `Asia/Shanghai`; as_of=one call to the existing recording clock, converted to UTC; all modules, exact module when supplied, no subtree, all four evidence states. `--subtree` requires `--module-id`. Empty timezone configuration is invalid as a zone and triggers the visible fallback below. Disabled/archived modules and their retained definitions/history are included; no lifecycle filtering or implicit activation.

The reusable entry point is `life_os.analytics.report(path, *, days=7, timezone_name="Asia/Shanghai", as_of=None, module_id=None, subtree=False, evidence=None)`. CLI supplies environment timezone configuration; direct callers supply timezone explicitly or use the same named default. The service validates all parameters, including strict days/bool/list types and UUIDs. Unknown module → `NOT_FOUND`. Invalid days/as_of/filter → `VALIDATION_ERROR` with an actionable parameter-specific message. An explicitly empty evidence list is invalid; omitted evidence means all. Success/error envelopes and exit codes follow existing query contracts, with no command ID or receipt. JSON is one object on stdout; human output is a concise Chinese summary of the same result with group details and exclusions. Warnings are present in the result, including JSON mode.

`result` contains `window`, `scope`, `selection`, `warnings`, `outside_scope`, `totals`, and `modules`. `modules` is ordered by module UUID, with current name, parent ID, own/effective state and the same four sections as `totals`: `activities`, `metrics`, `sessions`, `tasks`. Totals aggregate only selected modules, never ancestors outside scope. Metric groups remain separate even in totals. Scope states `hierarchy: "current"`, `include_inactive: true`, requested module/subtree and actual module IDs; moves affect subsequent reports. No historical tree reconstruction.

### Absolute time and calendar window

`as_of` accepts an offset-aware datetime or an ISO calendar timestamp with explicit `Z`/numeric offset, using the existing strict M5 calendar parser (no epochs, naive times or second-level offsets). Invalid/unrepresentable dates/windows give `VALIDATION_ERROR`. The normalized UTC instant is `end_at`. Convert it into the reporting zone to find today. `start_at` is local midnight on today minus N−1 calendar days, converted to UTC. All membership and duration arithmetic uses UTC instants and `[start_at, end_at)`; never subtract local wall clocks through DST. Days list the N local calendar dates with their clipped UTC start/end and `incomplete: true` for today, including an empty today at exact midnight. The top-level `today_incomplete` is always true. A midnight fold uses fold=0 (first occurrence); a midnight gap uses that fold=0 boundary converted through UTC (the forward-normalized boundary). Skipped local dates can have empty buckets.

Named zones use standard-library `ZoneInfo` and the installed IANA database; no automatic package installation or network lookup. Missing IANA data or invalid names produce `TIMEZONE_FALLBACK` in `warnings`, identify requested zone and machine-local fallback, and instruct the user to confirm machine timezone/DST settings and specify `--timezone` / `LIFE_OS_TIMEZONE` (install tzdata if needed). Fallback uses OS local-date conversions for **each boundary/instant**, not a single current fixed offset across DST. Window includes `timezone_source: "iana" | "machine"`, requested/resolved labels and local as_of with its offset. Machine fallback is visible but depends on OS settings; reproducibility across machines requires working IANA data and the same named zone. Local conversion failure is an actionable `VALIDATION_ERROR`.

### Revision and coverage selection

Select the globally largest revision for each stable activity/observation/task/session ID in one read transaction, before time/evidence selection; never count predecessors or resurrect an older matching revision. Current definition revisions remain pinned and current task/session states remain explicit facts. User selected policy B on 2026-11-17: `recorded_at` is **not** an as_of admission cutoff and never substitutes for occurrence/due/interval time. Later corrections/backfills can change a report with the same as_of; current done/complete feedback may have been recorded after as_of. The report states `revision_policy: "current_latest"`, `recorded_at_cutoff: false`, `historical_snapshot: false`. Only an unchanged store and identical time parameters reproduce a report. This is current recorded completion of tasks due before as_of, not proof of when completion happened.

Each section exposes `coverage`: `revision_rows`, `superseded_revisions`, `latest_records`, `evidence_counts` (all scoped latest), `included_records`, `included_evidence_counts`, and `exclusions` reason counts. Reasons are mutually exclusive and applied in this order: `evidence`, `unknown_time` / `no_due_at`, `outside_window`. Unused reasons remain 0. `outside_scope` counts latest identities outside the selected modules separately. Unknown occurrence records remain time-unallocated, not attributed to any day/window; their count is not a count of activity occurring in this window. Evidence unknown is independent of unknown time/completion. Zero counts describe the returned set and do not confirm that no other activity occurred.

### Activities and metrics

Activities use `occurred_at` membership; count stable IDs once. Return per-report-day counts, completion counts (`unknown`, `complete`, `partial`, `incomplete`, `not_applicable`) and evidence counts. Unknown occurrence is excluded from daily/window count and separately shown in coverage. Completion counts apply only to window-included activities, with null → not_applicable.

Metrics use their own `occurred_at`, never the linked activity's time. Groups are keyed by `(module_id, metric_id, definition_revision)` and expose original definition name/type/unit/aggregation, coverage, `aggregate: {value, status}`, `confirmed_zero_observations`, and `verified_zero_observations`. Groups exist for scoped latest observations even if every observation is excluded; an entirely absent observation set gives `groups: []`, `status: "no_data"`. Different modules, units, definitions or configuration revisions are never combined, even if apparently compatible; no conversion. Resolve each group's immutable definition, never current configuration. Unknown-time observations are excluded from aggregation.

For included compatible observations: numeric `sum/mean/min/max` aggregate values, `count` counts observations, `last` returns the primitive value ordered by `(occurred_at UTC, recorded_at UTC, observation_id)` ascending (also returns the selected `observation_id`), and `none` returns null with aggregate `status: "not_aggregated"`. Other nonempty aggregates use `status: "data"`. An empty group returns null / `no_data` for **all** strategies including count/sum. Booleans/text only support their existing count/last/none definitions; false and empty string are data, not missing values. Numeric computation uses Decimal over JSON decimal spellings; fractional results are emitted as finite JSON numbers, integral results as integers. Out-of-range fractional numeric output is an actionable validation error, never NaN/Infinity.

`confirmed_zero_observations` counts included numeric value=0 observations with explicit confirmation, `verified_zero_observations` counts value=0 with verified evidence. Neither extends confirmation to a whole window. Sum cancellation to zero, false, empty data, zero count/duration or missing feedback cannot establish Confirmed Zero. Existing literal confirmation text/reference cannot encode machine-checkable coverage of a module/window; no text parsing or invented coverage. Report-wide `zero_coverage_status` remains `unknown` (including when zero observations exist); no stored state, row or confirmation is added.

### Session recorded effort

For each latest selected session, intersect each active interval with the window. Closed intervals contribute to `closed_microseconds`; only an explicit running null-ended interval contributes to separate `provisional_microseconds`, using `as_of` as its temporary endpoint. A currently closed interval clipped at as_of remains in closed effort: this reports current stored intervals, not workflow as it was historically. An interval ending at window start or starting at end contributes nothing. A zero-length closed interval whose instant is in the window includes the session and contributes exactly zero. Session record count counts distinct included sessions, not intervals. Empty paused gaps do not include a session. Exclusions use `outside_window` when no interval intersects (including starts at/after as_of).

Split clipped UTC intervals at report-zone local midnights, preserving exact integer microseconds per day and total. Each duration pair also has `closed_minutes` / `provisional_minutes` strings: microseconds / 60,000,000, rounded once per displayed bucket/total to two decimal places with ROUND_HALF_UP; never sum rounded minutes or round stored facts. `closed_intervals` / `open_intervals` count intersecting stored intervals at total level and fragments per day (including explicit closed zero facts). `closed_status` / `provisional_status` distinguish `data` from `no_data`; numeric accumulator zero without compatible intervals is not observed zero. Human output shows no data in that case. Pauses, plans, last-action-to-end gaps and intention/outcome links add no duration. Cancelled effort remains included; workflow counts show running/paused/ended/cancelled independently. Different sessions' overlaps are **summed recorded effort**, not unique occupied wall time. Return `duration_semantics: "recorded_effort_not_deduplicated"`. Query never pauses/ends sessions, fills null endpoints or completes intentions.

### Tasks and zero denominators

Select latest tasks whose explicit `due_at` is within `[start_at, as_of)`, after scope/evidence selection. No due date is excluded as `no_due_at`, never inferred from creation/recording/plan/links. `due_tasks` includes cancelled tasks; `denominator` is noncancelled due tasks, `numerator` is their explicit done/complete count. `completion_rate` is a numeric fraction [0,1] or null; `rate_status` is `data` or `not_applicable` (zero denominator → N/A). This is **current completion of tasks due in the window**, not tasks completed during the window; there is no completed_at to establish the latter.

Return workflow counts across due tasks, completion counts across due tasks, plus `noncancelled_completion_counts` for the denominator. Cancelled and unknown/incomplete are independent axes and may overlap; do not sum them as a partition. Evidence never changes the legal workflow/completion pair. Incomplete does not mean failed; unknown is missing feedback, not zero completion. Zero numerator with positive denominator is a recorded 0 rate, not whole-window Confirmed Zero. Zero denominator remains null/N/A even with confirmed evidence. All section `zero_coverage_status` values stay unknown for the coverage limitation above.

### Persistence and projection boundary

One `mode=ro` connection, explicit read `BEGIN`, existing version check and no implicit initialization/migration, business writes, receipts, inferred facts, caches or persisted summary. Missing/old stores retain existing explicit-init errors. Service and CLI share exactly this query result. Memory holds the scoped current records; large-store streaming is unmeasured. Determinism requires identical store contents, parameters, timezone data and OS timezone settings when fallback is used.

M7 implements no standalone projection-export interface, Adapter, Notion access or external write/transfer. The M8 command below reuses its analytics.

## M8 local HTML report

```text
life-os [--json] report html DESTINATION [--timezone IANA] [--as-of ISO_OFFSET_TIME] [--config FILE]
```

Run against the existing local store selected by `LIFE_OS_DATA_DIR`. Defaults and validation for time match M7. Both windows share one as_of and one read-only SQLite connection and snapshot. The initial view is 7 days and all modules. The header displays the module scope and report-local calendar dates. The browser can switch periods and select from the indented current module tree, including inactive modules with retained history. Selecting a parent uses the same M7 scope as `--module-id ID --subtree`. Selecting a leaf uses its exact scope. All views include all four evidence states. Metric groups retain their module, definition and revision. The generated timestamp is separate from the statistics cutoff. Optional `--config FILE` reads declared module schedules from `scope.directory.*.schedule` for display only without altering stored facts or summary counts (`notion sync --html` forwards the same schedules automatically).

HTML displays stored closed intervals as recorded duration and shows provisional minutes separately. A scope with no compatible intervals displays `—`. An explicit zero displays as `0 分钟`. Positive values below one minute display as `不足 1 分钟` (`<1` in the chart tooltip), using exact microseconds before display rounding. At and above one minute, the HTML uses M7's rounded minutes and omits a trailing `.00`. Both duration charts plot M7's local daily buckets. A scope without closed data automatically shows the activity matrix for the most recent 7 days. The matrix distinguishes complete, partial, incomplete, activities for which completion feedback is inapplicable, scheduled awaiting-feedback days (`awaiting`), explicitly unscheduled days (`unscheduled`, rendered blank like pre-start with distinct accessible text), pre-start dates, and historical insufficient-info days (`unknown`, never retroactively inferred as unscheduled). Real recorded outcomes always take precedence over schedule display, and root/parent rows stay complete when any subtree activity is complete. Labels use the effective report timezone and the embedded timestamps preserve the exact instants.

The all-module view shows only roots in the activity matrix and module list. A collapsed root indicates the number of effectively active descendants. Selecting a module limits the matrix to its subtree. The module list keeps all roots visible and expands the effectively active descendants of the selected module's root. Clearing the module selection collapses the list again.

The expanded timeline follows the active period and module subtree, with optional record-type and day filters. A day filter includes sessions intersecting that day, and the timeline shows each included record once with its window-clipped intervals and separate closed/provisional amounts. Activity rows use the pinned event definition name and include the occurrence time, evidence, completion feedback and any text `fields.note`. Unknown occurrence time is excluded from the timeline and counted in the collapsed audit ledger, which also shows the four included evidence counts for each record type. Other custom fields, source references and revision history stay in the store.

The command creates one self-contained UTF-8 HTML file. `DESTINATION` must end in `.html` and its parent directory must exist. Existing destinations are left intact. The success envelope (schema version 1) has `result.destination` (absolute path), `result.as_of` (UTC timestamp), and `result.generated_at` (UTC timestamp). Human mode prints the result object. Invalid parameters return `VALIDATION_ERROR`, a missing parent returns `NOT_FOUND`, and an existing destination returns `CONFLICT`. Store and file I/O failures use the existing error envelope and exit codes. The store is never initialized, migrated or written by this command.

One embedded `#dailytrack-data` JSON payload supplies the aggregates, module tree and listed record details. The renderer escapes markup delimiters and the offline UI inserts record text with DOM text APIs. The file opens directly via `file://` and uses a `default-src 'none'` CSP with inline styles and script. Filters operate on the embedded data. The file contains data for every selectable scope, including hidden details. It makes zero external requests and has no live database connection.

## M9 Notion Adapter contract draft

版本 1 设计稿，已通过 M9 人审。适用于一份本地 SQLite 和一套专用 Notion 数据源。SQLite 保存权威事实和命令回执。ChatGPT 在用户明确授权后创建 `Inbox` 行，本地适配器更新入库结果并负责 `Daily Summary` 和 `Modules` 的业务写入。晨卡优先读有效今日 Advice，并以 `Daily Summary` 作事实参考。晨卡、晚间与周五规则见 [Notion 工作流 v1](NOTION_WORKFLOW.md)。截图及附件同步均在本契约范围之外。

字段名是建议在 Notion 使用的精确名称，类型是 API property 类型。每表恰有一个 `title`。`select` 只接受列出的选项，整数型 `number` 必须是非负安全整数。Notion `date` 为单点 UTC 时间，秒和小数秒均为零，禁止日期范围和仅有日期的值。2026-11-23 实际 REST 联调确认日期列截断到分钟，用户批准采用该精度。`occurred_at` 仍按下表使用文本保留原始偏移及精度，SQLite 仍保存首次成功回执的精确时间。传输文本字段均为纯文本，无链接、提及、附件或页面正文。清空 `date`、`number`、`select` 用 `null`，清空 `rich_text`、`relation` 用空数组。M10/M11 配置绑定批准的 `data_source_id` 并校验属性及枚举，权限不足和 schema 不符时报告错误。筛选视图只用于展示，访问通过 Notion 授权控制。写入职责由各写入方遵守，启用前须核实实际共享范围。 [Notion 字段类型](https://developers.notion.com/reference/property-object) · [Notion 字段值](https://developers.notion.com/reference/page-property-values)

### Inbox

每行是一条用户核对过的独立活动请求。创建方填写输入列，一次性写为 `待入库`。结果列初始为空，后续由本地适配器写入。以每行一次明确授权替代拉取时逐条弹窗，仍须先启用该数据源和路由的自动应用。按 `issued_at`、`source_id` 顺序处理独立条目。

| 字段 | Notion 类型 | 必填与值域 |
| --- | --- | --- |
| `title` | `title` | 必填，1–60 字单行非空脱敏纯文本（如 `英语听力 · 完成`；兼容旧版直接填 `source_id`）。不进入本地命令 payload 或指纹，幂等仍以 `source_id` 为准 |
| `schema_version` | `number` | 必填，整数 `1`，这是 Inbox 格式版本 |
| `source_id` | `rich_text` | 必填，`inbox:<uuidv4>`，小写连字符 UUID。创建方为每个逻辑请求生成一次，重试复用 |
| `command_type` | `select` | 必填，首版 `activity.record` |
| `route_key` | `rich_text` | 必填，已批准的本地路由代号，匹配 `^[a-z][a-z0-9_-]{0,47}$`，无 Notion Relation |
| `issued_at` | `date` | 必填，发起方生成该请求的实际时刻，重试时固定 |
| `occurred_at` | `rich_text` | 可空，ISO 8601 时间戳，带 `Z` 或数字偏移，至多三位小数。用文本保留原始偏移 |
| `occurrence_basis` | `select` | 必填，`reported`（明确发生时间）、`date_convention`（用户确认采用该日期在约定时区的 `22:00` 记账时间）、`unknown`。前两项要求 `occurred_at`，第三项要求为空 |
| `completion_status` | `select` | `complete`、`partial`、`incomplete`、`unknown`，或空值（完成反馈不适用） |
| `evidence_status` | `select` | 必填，`unverified` 或 `confirmed` |
| `confirmed_at` | `date` | 仅 `confirmed` 必填，取实际明确确认的时间。`unverified` 必须为空 |
| `status` | `select` | 必填，`待入库`、`已入库`、`需核对`。前者由创建方初始化，其余由适配器写入 |
| `command_id` | `rich_text` | 仅 `已入库` 必填，等于本地成功回执的 UUID |
| `imported_at` | `date` | 仅 `已入库` 必填，取首次成功回执的 `recorded_at`，向下截到 UTC 分钟 |
| `error_code` | `select` | 仅 `需核对` 必填，`invalid_row`、`route_unavailable`、`duplicate_source_id`、`conflict`、`local_rejected`。详细诊断留本机 |

- 本地路由代号冻结绑定 `(module_id, event_type_id, definition_revision)`、确认人别名及记账时区。变更这些值时配置新代号，保留旧绑定以重建原命令。首版只批准 `fields: {}` 即可通过原定义校验的路由。新入库要求路由获批且模块有效状态为 `active`。ChatGPT 使用用户明确提供的获批代号，云端模块关系、名称和时区均不参与路由。
- 将 `source_id` 的 UUID 部分用作 `command_id`，`issued_at` 取行内固定值。构造现有 v1 命令信封，`provenance.channel=agent`、`client_id=dailytrack-notion`、`actor=notion-inbox`，`source_ref` 取 `source_id`。使用 `date_convention` 时，校验发生时间是绑定时区的当地 `22:00` 且偏移相符，来源引用追加固定后缀 `:date_convention`。映射 `occurred_at` 和 `completion_status` 的空值为 `null`，`source_timezone` 为空。只有明确确认且提供实际确认时间时，才构造 `confirmation`，使用绑定的确认人别名、行内时间和该 `source_id` 作为 `reference`。提交授权和活动证据相互独立。缺实际时间的确认在创建时写为 `unverified`，已暂存且声称 `confirmed` 但缺时间的行按 `invalid_row` 处理。
- 创建响应不明时，先按 `source_id` 查已有行，查不清时留待核对。进入 `待入库` 后保持输入字段不变。处理前按 `source_id` 精确查询所有结果页，覆盖三种业务状态。同一 ID 多行时停止该 ID 的新入库，未入库行标为 `需核对 / duplicate_source_id`，保留已有成功回执和已入库行。相同 ID 的输入变化按冲突处理。不同 ID 代表不同请求，同一事项的追补或更正由本地流程处理。
- 结果列按状态写入。 `待入库` 的结果列为空，`已入库` 写入 `command_id`、`imported_at` 并清空 `error_code`，`需核对` 只写枚举错误并清空两个成功字段。 `invalid_row` 用于格式或字段组合错误，`route_unavailable` 用于新入库路由未知、未批准或模块不再有效，`conflict` 用于命令 ID 与已有回执指纹不符，`local_rejected` 用于其余确定性的本地拒绝。临时网络或存储故障保持可重试。
- 行唯一且输入校验通过后，入库调用现有命令解析及 `service.submit`。SQLite 成功而回写失败时，从固定输入重建同一规范命令，匹配原成功回执后回写，保留首次 `recorded_at`。模块后来停用或定义更新，仍可恢复原回执。仅为恢复回执时，若路由已停止接受新请求，须先确认本地已有匹配回执，防止走到新写入。回写仍须满足目的地和回执外传授权。需修复的请求先核对已有记录，再按实际情况提交新请求或在本地更正。
- 同日同一事项的追补或更正、含必填自定义字段、指标及父子状态传导继续走 [本地入库 SOP](AGENT_INTAKE_SOP.md)。回执存在归属或更正歧义时，ChatGPT 先请用户核对，再决定是否可暂存为独立活动。首版自动导入保留显式反馈，父子关系仅作展示。

### 两张出站表的共用字段

一个 `source_id` 在其数据源内对应一个逻辑行。Notion 页 ID 仅用于 API 寻址及关系值。upsert 按 `source_id` 精确查询并处理分页，确认零行才创建，一行则核对并更新，多行则报告冲突。查询未完成或创建结果不明且无法查实，报告待核对。保留命名、层级和 schema 变化前后的源 ID 映射。 [Notion 数据源查询](https://developers.notion.com/reference/query-a-data-source)

| 字段 | Notion 类型 | 必填与值域 |
| --- | --- | --- |
| `source_id` | `rich_text` | 必填，规律见各表 |
| `entity_type` | `select` | 必填，`Daily Summary` 固定 `daily_summary`，`Modules` 固定 `module` |
| `source_system` | `select` | 必填，`local_sqlite` |
| `schema_version` | `number` | 必填，整数 `1`，这是投影格式版本 |
| `snapshot_id` | `rich_text` | 必填，单次投影生成的随机小写 UUIDv4，两表共用 |
| `generated_at` | `date` | 必填，本机生成这次投影的时刻 |
| `sync_status` | `select` | 必填，`published`，表示这一行已成功写到 Notion。错误、冲突及最近完成发布的时刻由本地 `reconcile` 报告 |

先写完 `Modules` 并确认结果，再更新 `Daily Summary`。两条摘要均写入成功并校验读回后，记本地最近发布成功时间。读取时先核对两条固定的 `source_id` 各出现一次，标题、窗口天数、来源、类型、发布状态和字段值符合本表定义，再检查两行的 `snapshot_id`、`generated_at`、`as_of`、`timezone` 和 schema 版本一致。双行不齐、重复、字段不合法或批次不一致，摘要暂不可用。由于只保留两条滚动行，半程写入可能覆盖旧批次的一条，须待完整批次发布成功后恢复。

### Daily Summary

每套数据源保留两条滚动汇总，范围是已授权计入统计的精确模块集合，M7 统计复用同一份 SQLite 只读快照。日期、水位、别名和范围的调整更新原来的逻辑行。首版提供整体行动依据，粒度到窗口，无逐模块或逐日统计行。

| 字段 | Notion 类型 | 必填与值域 |
| --- | --- | --- |
| `title` | `title` | 必填，分别为 `7 日摘要`、`30 日摘要` |
| `source_id`（共用字段） | `rich_text` | `summary:7d`、`summary:30d`，分别对应两个固定窗口 |
| `window_days` | `number` | 必填，整数 `7` 或 `30` |
| `timezone` | `rich_text` | 必填，获批 IANA 时区名称，如 `Asia/Shanghai`。本机回退时区时暂停发布 |
| `window_start` | `date` | 必填，M7 窗口起点。取 `as_of` 所在时区当天减 `window_days - 1` 后的本地零点，按 M7 边界解析 |
| `as_of` | `date` | 必填，M7 截点。聚合前向下截到 UTC 分钟，两行共用，且不晚于 `generated_at`。统计区间 `[window_start, as_of)`，当天为部分日 |
| `activity_count` | `number` | 必填，窗口内且有发生时间的活动数，复用 M7 `activities.record_count` |
| `completion_complete_count`、`completion_partial_count`、`completion_incomplete_count`、`completion_unknown_count`、`completion_not_applicable_count` | `number` | 各自必填，来自入选活动的 `activities.completion_counts`，五项之和为 `activity_count` |
| `evidence_unknown_count`、`evidence_unverified_count`、`evidence_confirmed_count`、`evidence_verified_count` | `number` | 各自必填，来自 `activities.coverage.included_evidence_counts`，四项之和为 `activity_count` |
| `closed_duration_status` | `select` | 必填，若任一入选精确模块的 M7 `sessions.closed_status` 为 `data`，则为 `data`，其余为 `no_data` |
| `closed_minutes` | `number` | `data` 时必填，非负且至多两位小数。按 M7 求和入选模块的 `closed_microseconds` 后除以 60,000,000，以 ROUND_HALF_UP 舍入一次。`no_data` 时为空 |

按 M7 统计最新修订和当前层级，窗口内包含所有四种证据状态。零个入选记录仅表示这一范围的计数为零。`confirmed` 表示明确确认，`incomplete` 表示明确未完成，`unknown` 表示未知。没有发生时间的活动不分配到窗口。闭合时长是 M7 记录投入，重叠会话可累计。展示 `0` 分钟需结合 `data` 和舍入口径解读。窗口和截点描述统计范围，后续本地补录或更正仍可改变同一窗口的汇总。

晨间行动卡显示统计时区和以该时区表示的 `as_of`。以读取时刻在统计时区的日期确定今日零点。若 `as_of` 早于该零点，标为旧摘要，仍可引用对应窗口。恰好为零点时属于当日截点，统计区间仍在该时刻截止。Windows 关机期间，已授权的 Inbox 可继续暂存，摘要截点停留于上次发布值。`generated_at` 和阅读时间均不会刷新截点。对于缺失或不可用的摘要，仅说明统计暂不可用。根据可读摘要建议可执行行动，避免编造模块表现、前一晚的入库结果或未记录的完成情况。

### Modules

每个独立获批模块一行，含任意深度的直接父关系。展示权限与计入 `Daily Summary` 的权限分别确认。表内无统计分量。

| 字段 | Notion 类型 | 必填与值域 |
| --- | --- | --- |
| `title` | `title` | 必填，经用户核准可外传的显示别名，1–60 字，来自本机映射 |
| `source_id`（共用字段） | `rich_text` | `module:<uuidv4>`，首次为获批模块生成的随机投影 ID，本机持久保存与模块 UUID 的映射 |
| `module_state` | `select` | 必填，模块自身状态 `active`、`disabled`、`archived` |
| `evidence_status` | `select` | 必填，固定 `not_applicable`，模块目录行没有活动证据 |
| `parent_source_id` | `rich_text` | 可空，父模块获批且存在于本次投影时，填其 `source_id` |
| `parent` | `relation` | 单向自关联到 `Modules` 的数据源，0 或 1 个目标页。与 `parent_source_id` 同空或指向同一个获批的直接父模块 |

先确保获批模块页存在，再按 `parent_source_id` 解析目标页并设置 `parent`。关系使用指向本 `data_source_id` 的 `single_property`，适配器校验最多关联一页。根节点或直接父节点未获批时显式清空两个父字段。子节点通过查询父字段得到。改名或移动沿用同一投影 ID，经核准的别名才随之更新。继承的有效状态由本地模块树解析，不从 Notion 目录推断权限。目标页和关系值均写入并读回确认后，才算完成 `Modules` 发布。 [Notion 关系属性](https://developers.notion.com/reference/property-object#relation)

### 外传白名单与启用边界

| 通道 | 允许范围 | 核对方式 |
| --- | --- | --- |
| `Daily Summary` | 仅共用字段及本表列出的属性，固定标题、时间窗口和获批的活动及闭合时长汇总 | 本机显式批准精确模块 UUID 集合及本表统计组两者后启用。模块授权覆盖所选窗口内符合 M7 口径的该模块历史，空集合时暂停发布 |
| `Modules` | 仅共用字段及本表列出的属性，含获批别名、模块自身状态和获批直接父关系 | 节点逐个批准，包括要展示的当前停用或归档节点。别名检查内容，避免真实姓名、内部项目和私人领域标签 |
| `Inbox` | 仅上表结构化输入和协议状态字段。除回执 UUID、回执时间、状态和枚举错误码外，适配器不回传其它本地字段 | 云端暂存前逐条确认，使用已批准的脱敏代号和结构化反馈。待入库及需核对条目保留到处理完成。已入库条目的保留周期与清理规则在人审时确认 |

- 在同一 SQLite 快照中，按当前树和本地审批求出展示、统计各自的精确模块集合，再按 M7 的精确模块分量聚合。选中父节点不授予后代权限，敏感模块及其整个分支的排除优先于显式包含。健康、诊断、用药等分支在 v1 全部排除，覆盖 Inbox 路由、目录状态和父子关系、祖先与总览数字。移入敏感分支立即排除。已知有敏感历史的模块移出后仍保持排除，等本地重新核定。聚合只读取获批分量，禁止直接发布全局或子树合计。
- 用显式 schema 序列化。默认禁止自由文本、原始模块/活动/任务标题、备注、医疗值、配置和指标值、原始业务 UUID、分时明细、任务分母、临时时长、原始来源、来源链接、截图、附件、命令 payload、日志、SQL、备份、环境变量和凭据。投影 ID、Inbox 幂等 UUID、预审别名和协议日期是上述表格限定的结构化值。排除的模块及记录也不能出现在外部审计数字和错误说明中。
- 每套数据源、可用路由和出站范围在本机显式启用，权限最小化。`NOTION_TOKEN` 只通过本机环境变量提供，凭据、实际 ID 映射和运行状态留在仓库外。模块权限收回时立即停止后续外传，`reconcile` 报告旧摘要、目录页和关系等残留。按获批方式以新范围替换旧摘要，或清除、归档残留内容，再确认发布符合范围。Windows 关机时远端已发布内容仍须通过 Notion 访问权限或获批清理处理。归档不代表 Notion 历史永久清除。
- M11 用合成数据核实 ChatGPT 能在实际账号和工作区中创建带属性的 Inbox 项、读取两条摘要和遵守读写授权。调用能力取决于应用、权限和审批。互动触发和计划触发分别验证。 [ChatGPT 的 Notion 应用与设置](https://help.openai.com/en/articles/12532955-notion-app-and-setup-in-chatgpt) · [Notion MCP](https://www.notion.com/help/notion-mcp)

### Adapter 最小接口

| 草案接口 | 职责 |
| --- | --- |
| `export_projection(scope, as_of)` | M10。本地只读，按批准范围生成两表内存投影。`push --dry-run` 只在本机预览 |
| `upsert_projection(records)` | M10。校验目标和白名单，按稳定 `source_id` 更新，输出各表结果和脱敏错误 |
| `reconcile()` | M10。只读检查。用当前本地最新修订按远端截点复算白名单汇总，比较业务值，独立检查批次元数据。报告缺失、差异、重复、超范围残留、半程结果和最近成功发布时间。本地补录或更正可能造成差异 |
| `import_staged_changes()` | M11。读取 `待入库`、校验并提交符合条件的行，再回写结果。`pull --dry-run` 只读 Notion 和本机，预检输入和路由，提交时仍由服务执行最终校验 |

`sync` 在 pull 完成后执行 push，再按配置生成本地 HTML。需核对的行单独报告。拉取、提交或确认出现尚未解决的临时故障时，停止该次发布并留下可重试状态。入库成功后单独发生的推送或 HTML 生成错误不改变已保存回执。

## M10 出站命令与本地状态

- `life-os notion push --config FILE [--as-of ISO_OFFSET_TIME] [--dry-run]` 默认以生成时刻为截点。生成时刻和截点向下截到 UTC 分钟，聚合采用写入 Notion 的截点。两个窗口与目录使用同一次只读事务。时区回退或无法精确表示窗口起点会阻止摘要生成。目录按白名单别名和自身状态生成。统计只读取获批精确模块的活动和会话修订，按 M7 窗口筛选并合计。未批准统计组或有效统计集合为空时，`Daily Summary` 暂停，获批目录仍可发布。
- `--dry-run` 输出 `dry_run`、`summary_status`、`records`、`daily_7d`，配置 `dashboard_page_id` 时附带 `dashboard` 块预览。操作只读本地配置和 SQLite，无 Notion 请求及运行状态文件。预览的 `parent_source_id` 表示拟发布的直接父节点，`parent` 在预览中为空。已知的敏感历史用本机配置保留逐模块排除。`sensitive_branch_ids` 排除当前整个分支，`sensitive_history_ids` 排除列出的精确节点。配置示例见 [README](../README.md#第-2-步在仓库外创建配置文件)。
- `Adapter.export_projection(scope, as_of)` 返回本地投影（含 `daily_7d` 近 7 日按日脱敏汇总与 `matrix_30d` 近 30 日脱敏模块状态矩阵：仅获批别名、按日 `c/p/i/n` 编码（显式记录的 `unknown` 活动保留为 `u`，区别于没有记录；今天没有记录且无适用排期时只在界面留白）、模块生效起始日 `since`（取模块创建日期与获批子树最早活动日期之较小值，用于将建模块前的日期留白而非标为未知）、可选排期规则 `schedule`（来自 `scope.directory.*.schedule`，含必填 `effective_from` 与去重排序的 ISO 星期 `weekdays` `1`–`7`；`[]` 表示明确未排；可为单条规则或按生效日排序的规则列表；未配置时省略，显示态绝不写入 `days` 或汇总计数）、闭合时长与窗口汇总，不含任何事件标题、自由文本或未批准模块；根模块与有子模块的父级按日汇总；获批活动中有完成即显示 `c`，不被部分或未做拉低。无完成时维持部分、未做、未知的区分；叶子子模块保留混合状态规则。原始活动和各类计数不变）。`Adapter.upsert_projection(records)` 以批次原截点和元数据重新计算，批次或范围变动时在远端请求前拒绝。CLI 发布直接使用当次生成的投影，以一次 SQLite 快照完成目录、汇总和看板渲染。两个固定 Notion 数据源及可选的 `destination.dashboard_page_id`、`widget_state_page_id`、`widget_embed_url`（限 `https://`）、`dashboard_cover`（默认 `false`，清除顶图仅保留图标）经配置显式启用后才可访问。HTTP 固定使用 Notion API `2026-03-11`，校验列、选择项、自关联与看板页有效性，读取分页至结束。 [数据源查询](https://developers.notion.com/reference/query-a-data-source) · [属性规则](https://developers.notion.com/reference/property-object)
- 写入结果按两张表和获批 `source_id` 报告，可见 `pending`、`present`、`update_attempted` 和 `confirmed`，并附带 `dashboard_status`（`skipped` / `pending` / `confirmed`）。失败保留已写内容及每行已确认进度，以 `complete: false` 和脱敏 `error` 返回，CLI 退出码为 4。顺序为目录页面、直接父关系、目录读回、摘要更新、摘要读回、可选首页看板刷新。创建和更新页面时一并写入语义图标（`Daily Summary`：`📊`/`🗓️`；`Modules`：`🌿`/`⏸️`/`📦`）。配置 `dashboard_page_id` 时，使用 `PATCH /v1/blocks/{id}/children`（`position: {"type": "start"}`）先原子写入不超过两层嵌套的看板块树（状态横幅、4 栏 KPI、62/38 主双栏含 Mermaid 柱状图或 7 日节律与模块树、7 日明细表、折叠审计抽屉和分隔线），再删除状态文件中记录的旧受管块（始终跳过 `child_database` 和 `child_page`），并更新页面图标。发布错误可重试。某次创建结果不明时，该逻辑行先核对已有页面，仍查不到则停在 `NOTION_CREATE_UNCONFIRMED`，相同配置路径的后续发布继续核对。当唯一页可确认时复用。如果核对后仍无从确认，需先人工查清原请求，再经批准处理该条本机状态。
- `life-os notion reconcile --config FILE` 和 `Adapter.reconcile()` 仅读取两张数据源的当前活动页、本地配置和状态。核对缺失、重复、无效、超范围页和关系差异。发现同批不齐或批次混合时报告 `partial_batch`。逐条按有效摘要的远端截点用当前本地修订复算并报告差异字段。只有完整有效批次报告截点是否跨日。若当前范围暂停，远端固定摘要行也计为残留。最近成功批次附有本机有效统计范围摘要值，范围变更即使碰巧产生相同统计也可报告。旧页清理和 Notion 历史须另行核对和批准。
- 配置文件和相邻的 `<配置文件名>.state.local.json` 固定放在仓库外。状态绑定数据源和可选看板页 ID，保存待核对创建、最近一次两条摘要确认成功的时刻及范围摘要值、看板受管块 ID 列表（`dashboard_block_ids`）以及已上传看板题图与品牌图标的资源摘要（`dashboard_assets_hash`，用于避免重复上传）。更新审批范围时保留路径和状态文件，同一目的地只运行一个发布进程。

## M11 Inbox 命令与补跑

- 原本机配置可增加 `inbox.data_source_id` 和 `inbox.routes`。每条路由包含 `module_id`、`event_type_id`、`definition_revision`、`confirmer_alias`、`timezone`、`enabled` 及可选展示别名 `label`。模块与定义 UUID 指向本地记录，时区使用 IANA 名称。Inbox ID、两个出站数据源 ID 和可选看板页 ID 必须互不相同。`pull` 通过 `live_enabled` 和 `inbox` 启用。保留固定绑定并将退役路由设为 `enabled: false`，撤回目的地授权时移除 `inbox`。 [配置示例](../README.md#第-2-步在仓库外创建配置文件)
- `Adapter.import_staged_changes()` 和 `life-os notion pull --config FILE [--dry-run]` 先校验 Inbox schema，完整读取待入库分页，再按 `issued_at`、`source_id`、页面 ID 逐条处理。`activity.record` 的 `title` 接受 1–60 字单行脱敏文本（兼容旧版 `source_id`），且不进入本地业务命令或回执指纹。每个合法 ID 都单独进行无状态筛选的精确查重并读至最后一页。处理新活动时在 `service.submit` 的事务内检查路由、模块有效状态、敏感排除和固定定义。出现重复页时保留 `已入库` 页并更新其他相关页的结果。
- `--dry-run` 同时只读预检本地路由、定义和回执指纹。`would_import` 表示可尝试新提交，`已入库` 表示拟回写的匹配回执，`需核对` 带枚举错误。实际拉取的 `已入库` 表示已校验 Notion 回写响应。属性回写只允许 `status`、`command_id`、`imported_at`、`error_code` 四列，并同步设置页面状态图标（`✅` / `⚠️`）。恢复时按规范命令匹配已有成功回执，沿用首次时间。停用路由或模块仍可恢复匹配回执。敏感排除或路由绑定撤回时停止成功回执外传。缺失绑定按 `route_unavailable` 报告。
- `life-os notion prompt --config FILE [--template project|morning|evening|friday] [--enable-writes]` 渲染 [Notion 工作流 v1](NOTION_WORKFLOW.md) 的选定模板。默认 `project` 与只读／预演。可写版限 `project` 和 `evening`，需要启用 Inbox 并只读核实本机模块。仅授权晚间提交可自动发布次日建议；普通复盘只读，单独发布建议须明确请求。写入后回读核对。模板只用获批路由代号、别名、时区和相关 Notion ID。
- `life-os notion prompt --config FILE --output DESTINATION` 将相同的提示词直接写入新 UTF-8 文件（LF 换行），成功后输出文件绝对路径。JSON 模式返回 `result.destination`。父目录不存在时返回 `NOT_FOUND`，文件已存在时返回 `CONFLICT`，都不会覆盖已有文件。生成的安装指令使用中文，要求 GPT 的回复和 `Advice` 标题、要点跟随用户语言，协议属性和值保持原样。
- `life-os notion sync --config FILE [--as-of ISO_OFFSET_TIME] [--html DESTINATION]` 依次执行 pull、push（含可选首页看板刷新）和可选的本地报告。默认在 pull 完成后将当前时刻向下截到 UTC 分钟，发布和报告共用该截点。HTML 复用 M8 的新文件规则。同步结果包含 `pull`、`push`、`html`，未执行的阶段为 `null`。已成功标记的需核对条目允许继续发布。拉取中断或回写未获确认时，`complete` 为 `false`，退出码为 4，发布跳过，保留已处理行和故障位置。发布中断时跳过 HTML。发布和 HTML 阶段错误保留已提交回执。仓库另提供便携脚本 `scripts/notion-sync.ps1` 与 `scripts/register-notion-sync-task.ps1` 供 Windows 开机/唤醒静默补跑。 [Notion 查询筛选](https://developers.notion.com/reference/filter-data-source-entries) · [页面回写](https://developers.notion.com/reference/patch-page)

### 可选模块提升与历史回填

- `life-os notion upgrade-inbox --config FILE` 要求 `live_enabled`、已配置 Inbox 与 `NOTION_TOKEN`。它保留原 `command_type` 选项并补充 `module.promote`，添加两个可空的 `rich_text` 属性 `parent_route_key`、`migrate_source_ids`，并回读校验。升级完成后可另行配置 `inbox.auto_promote: true`。默认关闭，旧 Inbox schema 仍可用于活动入库；关闭时处理到提升行会返 `local_rejected`。
- GPT 用最具体的获批路由拆分日程。专属模块缺失时，按匹配的上级路由或 `inbox.fallback_route`（或可用的 `life`）暂存，标题用统一 `[主题]` 前缀。提升必须经用户明确确认。`module.promote` 的 `title` 是模块名，`route_key` 是新代号，可选父代号必须指向活跃且非敏感的获批路由。历史回填最多 100 个去重的 `inbox:<uuidv4>`，用逗号或空白分隔。需 `confirmed` 和 UTC 分钟精度的 `confirmed_at`，发生时间和完成状态留空，发生依据可空或为 `unknown`。同批后续活动须使用更晚的 `issued_at`。
- 一个 SQLite 事务内创建并核验模块、首版定义及所有回填副本，再按倒序清除原活动修订及其回执，最后检查外键。回填保留最新版的发生时刻、偏移、时区、字段、完成与证据状态及确认信息。来自敏感模块、关联指标、含修订绑定的核验信息或含新定义不支持字段的活动会整批拒绝。新模块加入已启用的统计范围，原活动也在范围内时总计不变。SQLite schema 5 和 M6 交换格式 1 保持兼容。
- 提交后先更新并原子替换本机配置，再回写旧已入库页的 `route_key`，最后确认提升行。首次确认失败可从原 `module.create` 回执重试配置和 Notion 回写，沿用首次入库时间。原页的 `source_id` 和结果字段保留，原活动本地回执由迁移后的活动回执取代。`pull --dry-run` 的 `would_promote` 报告目标路由、父路由及待迁移条数，不改变状态。

## Standalone PWA 展示层与可选 Advice 表（只读）

- `widget/` 提供零依赖、可部署到 Cloudflare Workers 或 Vercel 的只读独立 PWA 应用（逻辑与统计位于 `widget/core.js`，展示层拆分至零导入模块 `widget/ui.js`，含 `/manifest.webmanifest`、`/icon.png`、`/sw.js`、`/auth`、`/logout`）。应用只读取本机发布到 `widget_state_page_id` 的脱敏 `DAILYTRACK_WIDGET_SNAPSHOT_V1` 代码块、Notion `Inbox` 近期脱敏行（用于实时叠加 `待入库` 与跳转链接）及可选的 `Advice` 数据源，不读取本地 SQLite，不向本地或 Notion 写入业务事实。
- 配置 Inbox 时，V1 快照附带 `route_map`（当前启用、有效状态为活跃、非敏感的路由代号 → 别名）及每个 `modules[]` 元素的 `route_key`（该模块字典序最小的可用代号，或 `null`）。未配置 Inbox 时两个字段均省略。历史回填可把 `since` 提前到获批子树的最早活动日，并重算 `days` 与获批父模块聚合。Widget 客户端可用快照路由更新活动归属，旧快照可沿用环境映射。Inbox 临时叠加和活动链接须识别 `command_type` 并只接收 `activity.record`，因为提升行的空发生时间会触发旧客户端使用 `issued_at`。当模块附带可选 `schedule` 时，前端仅在 `effective_from` 当日及之后、且当日无真实结果时区分明确未排（`off`，低调留白并保留独立无障碍文案）与已排待反馈（`w`，轻量空心圆点）；早于 `effective_from` 或未配置排期时保持历史无足够信息（`u`，不倒推未排）。真实结果（含待入库叠加）始终优先，且完成率分母保持 `c + p + i` 不变。
- 前端内置简体中文（`zh-CN`）、繁體中文（`zh-TW`）、English（`en`）与日本語（`ja`）四语界面与按语言精确匹配的系统字体栈（`PingFang SC/TC`、`Hiragino Sans/Mincho`、`Segoe UI`、`Yu Gothic/Mincho`、`Noto Sans/Serif CJK`），保持零外链字体请求与严格 CSP。
- 浏览器会话通过一次性链接 `/?k=<WIDGET_KEY>` 或 `POST /auth` 建立 `HttpOnly; SameSite=Lax`（HTTPS 下附带 `Secure`）Cookie 并 302/303 重定向至不含密钥的 `/`；未鉴权浏览器访问返回 `401` 解锁页，错误密钥或未鉴权 `?format=json` 请求返回 `403`。所有数据响应强制携带 `Cache-Control: private, no-store, max-age=0`、`X-Robots-Tag: noindex, nofollow` 与 `Referrer-Policy: no-referrer`。
- 可选 Notion `Advice` 表（`destination.advice_data_source_id` 与服务端 `ADVICE_DATA_SOURCE_ID` 指向同一数据源）仅含四个属性：`title`（title，脱敏重点）、`target_date`（rich_text，统计时区 `YYYY-MM-DD`）、`bullets`（rich_text，真实换行分隔，1–5 条行动）、`generated_at`（date，实际 UTC 分钟生成时刻）。GPT 写入属性并回读。PWA 优先按统计时区的当天日期精确查询并完整分页。查全后没有唯一有效今日卡时，保留带标签的未来／过去回退。今日查询失败或结果不完整时隐藏 Advice。AI 建议只用于展示。

## M12-A local planning preview

See the [versioned day plan and focus evidence contract](ELASTIC_PLANNING_CONTRACT.md) for the local `planning preview` input, output and synthetic display fixtures. M12-A uses the existing activity confirmation fields and CLI response envelope.

## Extension rule

Add a command only with a validated payload type, response/error shape and targeted tests. An incompatible envelope change increments its schema version and documents compatibility; changes to stored DB schema, exchange format or metric definition use their own versions. Do not pretend a version field alone implements backward compatibility.

Future transports may add delivery metadata outside this envelope without changing business semantics. Never make chat text, email bodies or NFC contents executable instructions. NFC triggers should resolve opaque non-secret identifiers locally; credentials stay outside the tag and repository.

## M12-C 弹性计划闭环

[M12 v1 契约](ELASTIC_PLANNING_CONTRACT.md#m12-c-本机写入与同步) 定义可选本机 `planning_manifest`、受控的 Inbox `focus_ref` 及 Widget State 可选 `planning`／`planning_days` 白名单。未配置时沿用旧快照与旧 Inbox。Advice 继续使用原四字段；命令与回执继续使用现有 v1 契约。运行时入口为 `life-os notion prompt --template planning`，使用方法见 [Notion 工作流](NOTION_WORKFLOW.md#m12-c-弹性计划与重点回执模板)。
