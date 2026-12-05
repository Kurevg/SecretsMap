# Account catalog: specification

**Revision 6** · stage 1 (working catalog and CLI), stage 2 (encryption and access), stage 3 (analytics and graph export)

The catalog stores **metadata of accounts and the links between them** (sign-in methods, where a secret is kept, dependencies, recovery). It never stores secrets. This file is the source of truth for the implementation; the user guide is `README.md`.

## How to read this document

- **Numbering.** Every section has a stable number (`1.7`, `2.9`, `3.8`). The number is the address used in the harness prompts and in the notes of the project. A new rule is added as a new subsection at the end of its section; a new stage is a new top-level section. A number is never reused for something else.
- **Stages.** Section 1 specifies stage 1, section 2 stage 2, section 3 stage 3. Sections 1.x describe the plain-folder behavior unless they say otherwise.
- **Language.** All user-facing messages of the tool are in English. The exact wording is implementation-defined, except the codes (`E01`, `W01`, ...), field names, keys, enum values and the literal strings quoted in this document.
- **Binding and indicative.** Behavior described in a section is binding. Function and file names marked "indicative" can change, the behavior behind them cannot.

## Where to find what

| I need | Section |
|---|---|
| Record fields, method types, `factor` and `role` | 1.5 |
| Validator codes `E01` to `E14`, `W01` to `W08` | 1.6 |
| Commands `new`, `show`, `edit`, `validate`, `find`, `children`, `archive`, `delete` | 1.7 |
| Encrypted mode, passphrase, file format | 2.4, 2.5, 2.6 |
| `encrypt-catalog`, `decrypt-catalog`, `change-passphrase` | 2.9 |
| `shell` | 2.10, 3.12 |
| Threat model | 2.3 |
| `report` (seven reports) | 3.7 |
| `audit` (checks A01 to A08) | 3.8 |
| `export-graph` and `--clean` | 3.10, 3.11 |
| Constants and settings | 3.4 |
| Tests and acceptance | 1.10, 2.13, 3.14 |
| Assumptions to confirm | 1.11, 2.15, 3.16 |

## Revision history

| Revision | Change |
|---|---|
| 1, 2 | Stage 1: schema, validator, commands `new`, `find`, `children`, `archive`, `delete`; `factor` and `role`; removal of `description`, `ext`, `required`; numbered menus; labels by value |
| 3 | Commands `show` and `edit` (1.7); zero-based method indexes (1.6); the edit actions table (1.7); test sets 11 and 12 (1.10); assumptions 7 to 9 (1.11). Messages and license changed to English and GPL v3 |
| 4 | Section 2 (stage 2: encryption, passphrase, encrypted mode, new commands) and pointers to it in 1.1, 1.2, 1.3, 1.7, 1.8, 1.9, 1.10 |
| 5 | Section 3 (stage 3: read-only `report` and `audit`, `export-graph`, `settings.py`, the amendment of `shell`) and pointers to it in 1.1, 1.3, 2.10, 2.14 |
| 6 | The sections are renumbered so that the numbering starts at 1 (old 2.x is now 1.x, old 3.x is 2.x, old 4.x is 3.x); contents, reading guide and revision table added; no rule is changed |

## Contents

**[1. Stage 1: working catalog and CLI](#1-stage-1-working-catalog-and-cli)**

- [1.1. Purpose and scope](#11-purpose-and-scope)
- [1.2. Accepted decisions](#12-accepted-decisions)
- [1.3. Structure](#13-structure)
- [1.4. Identifiers](#14-identifiers)
- [1.5. Record schema](#15-record-schema)
- [1.6. Validator rules](#16-validator-rules)
- [1.7. Commands](#17-commands)
- [1.8. File handling](#18-file-handling)
- [1.9. Stage 1 security constraints](#19-stage-1-security-constraints)
- [1.10. Testing and acceptance criteria](#110-testing-and-acceptance-criteria)
- [1.11. Assumptions to confirm](#111-assumptions-to-confirm)

**[2. Stage 2: encryption, protection and access](#2-stage-2-encryption-protection-and-access)**

- [2.1. Purpose and scope](#21-purpose-and-scope)
- [2.2. Accepted decisions](#22-accepted-decisions)
- [2.3. Threat model and assumptions](#23-threat-model-and-assumptions)
- [2.4. Modes and path](#24-modes-and-path)
- [2.5. Passphrase](#25-passphrase)
- [2.6. File format](#26-file-format)
- [2.7. Code structure](#27-code-structure)
- [2.8. Writing and the previous generation](#28-writing-and-the-previous-generation)
- [2.9. Commands](#29-commands)
- [2.10. Session shell](#210-session-shell)
- [2.11. Operating rules and scenarios](#211-operating-rules-and-scenarios)
- [2.12. Verified compatibility](#212-verified-compatibility)
- [2.13. Testing and acceptance](#213-testing-and-acceptance)
- [2.14. Changes to stage 1 code](#214-changes-to-stage-1-code)
- [2.15. Confirmed assumptions](#215-confirmed-assumptions)

**[3. Stage 3: analytics and graph export](#3-stage-3-analytics-and-graph-export)**

- [3.1. Purpose and scope](#31-purpose-and-scope)
- [3.2. Accepted decisions](#32-accepted-decisions)
- [3.3. Structure](#33-structure)
- [3.4. Settings](#34-settings)
- [3.5. Additions to model.py and graph.py](#35-additions-to-modelpy-and-graphpy)
- [3.6. Shared filters and record scope](#36-shared-filters-and-record-scope)
- [3.7. report](#37-report)
- [3.8. audit](#38-audit)
- [3.9. Rules common to report and audit](#39-rules-common-to-report-and-audit)
- [3.10. export-graph](#310-export-graph)
- [3.11. export-graph --clean DST_DIR](#311-export-graph---clean-dst_dir)
- [3.12. shell amendment](#312-shell-amendment)
- [3.13. Security constraints and facts](#313-security-constraints-and-facts)
- [3.14. Testing and acceptance](#314-testing-and-acceptance)
- [3.15. Changes to code of stages 1 and 2](#315-changes-to-code-of-stages-1-and-2)
- [3.16. Assumptions to confirm](#316-assumptions-to-confirm)

---

# 1. Stage 1: working catalog and CLI

## 1.1. Purpose and scope

Stage 1 (section 1) delivers a working catalog with the basic cycle: create a record, view it, edit it (by the `edit` command, or in a text editor while the catalog is a plain folder), validate, search, archive, delete.

**In scope:** record schema, validator, commands `new`, `show`, `edit`, `validate`, `find`, `children`, `archive`, `delete`, tests, README.

**Out of scope of stage 1:** encryption, passphrase and the encrypted mode (specified in section 2, stage 2), and, for stage 3 (specified in section 3) and stage 4 (not specified here), computed metrics, analytics (cycles, single points of failure, overdue rotation, weak protection, the "secret stored in a vault below the required level" check, interpretation of `factor` and `role`), KeePass import, change history, UI. In the plain-folder mode the tool encrypts nothing. Development and tests use **fictional data only**; real records must not be placed in plaintext in a synchronized folder (the encrypted mode of section 2 is for real data).

## 1.2. Accepted decisions

| Area | Decision |
|---|---|
| Unit of accounting | Accounts only. SIM, TOTP, recovery, etc. are described by methods inside a record |
| Files | One record = one YAML file. The catalog is flat, no subfolders |
| ID | `<service slug>-<4 random chars>`, immutable, e.g. `gmail-k7x2` |
| File name | `<id>.yaml` for active, `<id>.archived.yaml` for archived records |
| Criticality | `critical`, `useful`, `trivial`; mapped to vaults `vault1`, `vault2`, `vault3` |
| Status | `active`, `archived` |
| Login | Section `auth_methods`: everything that participates in sign-in, including the second factor |
| Recovery | Section `recovery`: everything that does not participate in sign-in (backup mailboxes, recovery codes, SMS recovery) |
| Factor | `factor: first \| second` on each `auth_methods` item: which authentication factor the method belongs to |
| Role | `role: main \| alternative` on each `auth_methods` item: whether the method is the main way or a substitute for the main way within its factor |
| Links | Defined only by the `via` field inside methods. The graph is computed by reverse lookup |
| Labels (`label`) | Opaque identifiers of a shared physical object or secret (`pw-a`, `phone-main`, `yubikey-main`). Labels are compared **by value only**, regardless of method type and section; the section and type are always shown in output |
| Free text | Only the field `notes` (record level) and `note` (method level). There are no comments in YAML, no `description`, no `ext` |
| Archive | The account is alive but unused. Login data is kept |
| Deletion | Only when the account has been deleted in the service. Refused while the record is referenced. Confirmed by retyping the ID (`--confirm ID` under `--no-input`) |
| Program | Utility with subcommands; missing parameters are requested by dialog; `--no-input` disables dialog |
| Dialog selection | Fixed lists are chosen **by number** in the dialog. Command-line parameters always use explicit names |
| Language and dependencies | Python, [PyYAML](https://github.com/yaml/pyyaml); the encrypted mode (section 2) additionally needs [pyrage](https://github.com/woodruffw/pyrage), imported in one file only and not needed in the plain-folder mode |

## 1.3. Structure

**Data catalog** (path is supplied externally, the tool never creates it; in the encrypted mode the path may also point to one encrypted file, see 2.4):
```
catalog/
  bank-x7k2.yaml
  gmail-m3q9.yaml
  forum-a1b2.archived.yaml
  .stignore               (created by the user, contains: *.tmp)
```

**Scripts directory** (separate, outside the data catalog):
```
catalog-scripts/
  catalog.py              entry point, thin argparse layer
  catalogtool/
    __init__.py
    config.py             .env parsing, catalog path resolution
    model.py              constants, type tables, numbering tables, ID generation, date normalization
    store.py              reading and writing files (the only place that touches the filesystem)
    records.py            YAML loading, record assembly
    validate.py           rules E**/W**
    graph.py              via links, children, shared labels
    commands.py           new, show, edit, validate, find, children, archive, delete
    dialog.py             input() wrappers, numbered menus, --method parsing, edit menu
    settings.py           stage 3: all tunable constants, see 3.4
    filters.py            stage 3: shared filter layer of find and report, see 3.6
    analytics.py          stage 3: report command, see 3.7
    audit.py              stage 3: audit command, see 3.8
    export_graph.py       stage 3: export-graph command, see 3.10
    protect/              stage 2 only, see 2.7
  tests/
  .env.example            CATALOG_DIR=/path/to/catalog
  requirements.txt        PyYAML, pyrage
  README.md
```

**Path configuration.** Priority: `--catalog PATH`, then the `CATALOG_DIR` environment variable, then `.env` next to `catalog.py`. `.env` format: `KEY=VALUE` lines; empty lines and lines starting with `#` are skipped; the value may be in single or double quotes; no substitutions. If the catalog path does not exist, the tool exits with an error and creates nothing (the only commands that create a path are `encrypt-catalog` and, for files inside an existing empty folder, `decrypt-catalog`, see 2.9).

`.env` is per-device (paths differ between Windows and Android) and must be excluded from synchronization. It holds only the path; the passphrase, keys and any other secret must never be placed there. The `python-dotenv` library is not used.

**`store.py` layer.** The only module that works with the filesystem. Interface: list file names, read, atomic write, delete. Stage 2 extends it with `commit()` and `close()` and adds the encrypted implementation behind the same interface (2.7).

## 1.4. Identifiers

- Format: `^[a-z0-9]+(-[a-z0-9]+)*-[a-z0-9]{4}$`.
- The slug is derived from `service`: lowercase, characters outside `[a-z0-9]` replaced by `-`, repeats collapsed, edges trimmed. If the slug is empty, `acc` is used.
- Suffix: 4 characters from the alphabet `abcdefghjkmnpqrstuvwxyz23456789` (no `i l o 0 1`), generated with `secrets`.
- On creation, absence of the same ID among all files (active and archived) is checked. On collision the suffix is regenerated.
- The ID never changes. A status change changes only the file name.

## 1.5. Record schema

Key order when the tool writes a file:

```yaml
schema_version: 1
id: bank-x7k2
title: Main bank
service: examplebank
kind: bank
status: active
criticality: critical
created: "2024-03-01"

auth_methods:
  - type: password
    factor: first
    role: main
    storage: vault1
    label: pw-a
    rotation_days: 365
    rotated: "2025-06-01"
  - type: sso
    factor: first
    role: alternative
    via: gmail-m3q9
  - type: totp
    factor: second
    role: main
    storage: vault1
  - type: sms
    factor: second
    role: alternative
    label: phone-main
  - type: hardware_key
    factor: second
    role: alternative
    label: yubikey-main

recovery:
  - type: account_recovery
    via: gmail-m3q9
  - type: sms
    label: phone-main
  - type: recovery_codes
    storage: vault1

archive:
  date: "2026-11-15"
  reason: "service does not allow account deletion (previous criticality: critical)"

notes: ""
```

**Top-level fields**

| Field | Type | Required |
|---|---|---|
| `schema_version` | int, equals 1 | yes |
| `id` | str per 1.4, matches the file name | yes |
| `title` | non-empty str | yes |
| `service` | non-empty str | yes |
| `status` | `active` or `archived`, matches the file name suffix | yes |
| `criticality` | `critical`, `useful`, `trivial` | yes |
| `created` | ISO date `YYYY-MM-DD` | yes |
| `auth_methods` | list | yes (empty is allowed with a warning) |
| `recovery` | list | no (absence = empty list) |
| `kind`, `notes` | str | no |
| `archive` | mapping `{date, reason}` | required for `archived`, forbidden for `active` |

Fields `description`, `ext` and any other unknown top-level field give warning W01.

**Method fields**

Key order inside a method when written by the tool: `type`, `factor`, `role`, `storage`, `via`, `label`, `note`, `rotation_days`, `rotated`.

| Field | Meaning | Allowed in |
|---|---|---|
| `type` | method type (required) | both sections |
| `factor` | `first` or `second` | `auth_methods` only |
| `role` | `main` or `alternative` | `auth_methods` only |
| `storage` | `vault1`, `vault2` or `vault3` | both sections; forbidden for `hardware_key` |
| `via` | ID of an existing record, not equal to the record's own ID | both sections |
| `label` | non-empty string | both sections |
| `note` | str | both sections |
| `rotation_days` | positive integer | only methods that have `storage` |
| `rotated` | ISO date | only methods that have `storage` |

A field `required` or any other unknown method field gives warning W01.

**Meaning of `factor` and `role`** (to be documented in the README in full; stage 1 only validates and stores them):
- `factor` says which authentication step the method belongs to: `first` (the primary credential, e.g. password, SSO, passkey) or `second` (an additional confirmation, e.g. TOTP, SMS code, code delivered to another account, hardware key).
- `role` says whether the method is the usual way (`main`) or one of several interchangeable ways to pass the same factor (`alternative`). Example: password is `first/main`, SSO on the same account is `first/alternative`; TOTP is `second/main`, SMS fallback is `second/alternative`.
- A method needed at every sign-in is `main`. An `alternative` can replace a `main` of the same factor. The tool does not enforce any consistency between these fields in stage 1.

**Defaults when the fields are absent in a file** (e.g. hand-edited records): `role` is `main`. `factor` is taken from the type table below; for `other` it stays undefined (no error). `new` always writes both fields explicitly.

**Types and required bindings**

`auth_methods`:

| Type | Binding | Default factor |
|---|---|---|
| `password` | `storage` required | `first` |
| `sso` | `via` required | `first` |
| `passkey` | `storage` or `label`, at least one (both allowed) | `first` |
| `totp` | `storage` required | `second` |
| `sms` | `label` required (phone) | `second` |
| `code_delivery` | `via` required | `second` |
| `hardware_key` | `label` required; `storage` forbidden | `second` |
| `other` | `note` required | undefined in files; in dialog and `--method`: `first` if the record has no earlier methods, otherwise `second` |

`recovery`:

| Type | Binding |
|---|---|
| `account_recovery` | `via` required |
| `sms` | `label` required (phone) |
| `recovery_codes` | `storage` required |
| `other` | `note` required |

The type tables, default factors and numbering tables (1.7) live in `model.py`, not in files.

**Dates.** On reading, both strings (`"2024-03-01"`) and YAML dates are accepted (a phone editor may strip the quotes) and normalized. Values with a time component are invalid. On writing, all dates are always emitted as quoted strings.

## 1.6. Validator rules

Message format: `[ERROR E12] bank-x7k2: auth_methods[3].via: <message in English>`. Indexes in the path (`auth_methods[3]`, `recovery[0]`) are **zero-based** and count within their section in file order; `show` and `edit` use the same numbering. Summary line: records N (active A, archived B), errors X, warnings Y. Exit code of `validate`: 0 without errors, 1 with errors (with `--strict` also on warnings).

**Errors**

| Code | Condition |
|---|---|
| E01 | File unreadable: not UTF-8, not YAML, duplicate keys in a mapping, root is not a mapping |
| E02 | `schema_version` missing or not equal to 1 |
| E03 | Required field missing or wrong type (including `auth_methods` not being a list) |
| E04 | `id` does not match the format or does not match the file name |
| E05 | Two files with the same `id` (including `x.yaml` and `x.archived.yaml`) |
| E06 | `status` invalid or does not match the file name suffix |
| E07 | `criticality` invalid |
| E08 | Date not in ISO format (`created`, `rotated`, `archive.date`) |
| E09 | Unknown method `type` for the section |
| E10 | Required binding for the type is missing (including: `label` missing for `hardware_key` in `auth_methods`; `label` missing for `sms` in either section) |
| E11 | Invalid value: `storage` not in `vault1..3`, `via` not matching the ID format, `label` empty |
| E12 | `via` points to a nonexistent record or to the record itself |
| E13 | `archive` block: missing or incomplete for `archived`, present for `active` |
| E14 | Wrong types or values of optional fields (`rotation_days`, `rotated` type, `note`, `notes`, `kind`, etc.); `factor` not in `first, second`; `role` not in `main, alternative`; `factor` or `role` present in `recovery`; `rotation_days` or `rotated` on a method without `storage`; `storage` present on `hardware_key` |

**Warnings**

| Code | Condition |
|---|---|
| W01 | Unknown field on the top level or inside a method (this includes the removed fields `description`, `ext`, `required`) |
| W02 | Empty `auth_methods` |
| W03 | Extra file in the catalog: name does not match the record pattern, including `*.sync-conflict-*`. Files and folders starting with a dot, and `*.tmp`, are ignored |
| W04 | Archived record: `criticality` is not `trivial` |
| W05 | Archived record: some `storage` is not `vault3` |
| W06 | Archived record: a `password` method has a `label` |
| W07 | Archived record: `password` has no `rotated`, or `rotated` is earlier than `archive.date` |
| W08 | An archived record is referenced via `via` from **active** records (references from archived records are allowed) |

References are counted from both sections. For the E12 check, a record is considered existing if a file with a correctly formatted name exists, even if its content is corrupted.

## 1.7. Commands

Common parameters: `--catalog PATH`, `--no-input`. In the encrypted mode (section 2) every command first asks for the passphrase (2.5); `--no-input` does not remove that question. Exit codes: 0 success, 1 error or refusal, 2 invalid parameters. Messages are in English. Console output on Windows must not crash on encoding (`errors="replace"`). After `new`, `edit`, `archive`, `delete` the full `validate` report is printed; errors in other records do not block the operation.

**Numbering tables** (fixed in `model.py`, never renumbered). Used only by the dialog:

| List | Numbers |
|---|---|
| `auth_methods` types | 1 `password`, 2 `sso`, 3 `passkey`, 4 `totp`, 5 `sms`, 6 `code_delivery`, 7 `hardware_key`, 8 `other` |
| `recovery` types | 1 `account_recovery`, 2 `sms`, 3 `recovery_codes`, 4 `other` |
| Vaults | 1 `vault1`, 2 `vault2`, 3 `vault3` |
| Criticality | 1 `critical`, 2 `useful`, 3 `trivial` |
| Factor | 1 `first`, 2 `second` |
| Role | 1 `main`, 2 `alternative` |
| Edit actions (`edit` dialog) | 1 `title`, 2 `service`, 3 `kind`, 4 `criticality`, 5 `notes`, 6 add sign-in method, 7 replace sign-in method, 8 remove sign-in method, 9 add recovery method, 10 replace recovery method, 11 remove recovery method |

**Dialog rules (apply to all numbered prompts)**
- Each menu prints its numbered list. Only digits from the list are accepted; anything else is rejected with a message and asked again.
- A default value, if any, is shown in brackets; empty Enter accepts it.
- Empty Enter in the type menu of a method loop ends that loop.
- Prompts without a default (criticality, type selection when it is not ending a loop) do not accept an empty Enter, except where stated otherwise below.

**`validate [--strict]`** validates the whole catalog per 1.6.

**`find`** filters combine with AND.
- Record-level filters: `--status`, `--criticality`, `--kind`, `--service`, `--text` (case-insensitive substring in `id`, `title`, `service`, `kind`, `notes`).
- Method-level filters: `--method TYPE`, `--label X`, `--via ID`, `--storage vaultN`. They search both sections. A method matches only if it satisfies **all** the given method-level filters at once.
- Output without method-level filters: one line per record, columns `ID | STATUS | CRITICALITY | TITLE`.
- Output with at least one method-level filter: **one line per matching method**, columns `ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE`, where `SECTION` is `auth_methods` or `recovery`. The matched value (label, via, storage) may be appended as an extra column.
- Sorting: by ID, then section (`auth_methods` first), then position in the list. An empty result prints a "nothing found" message with exit code 0.

**`children ID`** lists records that reference `ID` via `via`: ID, title, status, section (`auth_methods` or `recovery`), method type; one line per reference. A nonexistent ID gives exit code 1.

**`show ID`**
1. Refuse (exit 1) if the record is not found or is unreadable (E01).
2. Read-only: nothing is written and no `validate` report is printed.
3. Prints the whole record: `id`, `title`, `service`, `kind`, `status`, `criticality`, `created`, the `archive` block (`date`, `reason`) for archived records, `notes`, then the sections `auth_methods` and `recovery`. Each method is one line `[N] type key=value ...`, where N is the zero-based index within the section (the numbering of the `validate` messages, 1.6) and the keys present are shown in the key order of 1.5. An empty section prints `(none)`.
4. Fields not defined by 1.5 (W01) are printed too, after the known ones (`key: value` on the top level, `key=value` inside a method line), so that nothing stored in a record is hidden from the user.
5. The exact layout is implementation-defined; the index form `[N]`, the key names and the values must be identifiable.

**`edit ID [options]`**
- Parameters, all optional:
  - `--title TEXT`, `--service TEXT`, `--kind TEXT`, `--criticality critical|useful|trivial`, `--notes TEXT`. An empty string for `--kind` or `--notes` clears the field (the key is removed). An empty `--title` or `--service`, or an invalid `--criticality`, gives exit code 2.
  - `--add-method SPEC`, `--add-recovery SPEC` (repeatable). SPEC has exactly the syntax and limits of `--method` and `--recovery` of `new` (same keys, no commas in values, `note` cannot be given on the command line; for types that require `note`, i.e. `other`, use the dialog).
  - `--replace-method N SPEC`, `--replace-recovery N SPEC` (repeatable): replace the method with index N by SPEC as a whole; the old method's fields, including `note` and unknown fields, are not carried over.
  - `--remove-method N`, `--remove-recovery N` (repeatable).
  - Every N is the zero-based index in the record **before** the edit (1.6), so several replace or remove options in one command do not shift each other. The same N given twice, or in both remove and replace, or an N out of range: exit code 2.
- Not editable by any option: `schema_version`, `id`, `status`, `created`, `archive`. The status is changed only by `archive`. Archived records can be edited; their `archive` block stays as it is.
- Order of application: replacements and removals by original index, then additions in command-line order appended to the end of their section. A method added or replaced without `factor` or `role` gets the defaults of `new` (1.5 table for `factor`; `role` is `alternative` if a preceding method in the resulting list has the same effective factor, otherwise `main`).
- Behavior:
  1. Refuse (exit 1) if the record is not found or is unreadable (E01).
  2. If no change parameter is given: in the normal mode the dialog below starts; under `--no-input` the exit code is 2.
  3. The new record is built in memory. Unknown fields (W01), on the top level and inside methods that are not replaced, are preserved unchanged. The error-level checks (E codes) of this record are run, as for `new`, including E12 for `via`. On any error: print it, write nothing, exit 1.
  4. A summary of the changes is printed (field: old value, new value; methods added, replaced or removed, each in the one-line form of `show`). In the normal mode the question "Apply? [Y/n]" (default yes) follows; under `--no-input` there is no question. On "no": nothing is written, exit 1.
  5. The record is written atomically under the same file name (1.8; key order of 1.5; dates as quoted strings), then the `validate` report is printed.
- **Dialog** (normal mode, no change parameters). The record is shown as by `show`, then the menu "Edit actions" (table in this section, numbers 1 to 11). The chosen action is executed in memory, then the menu is shown again; empty Enter finishes. Finishing without changes prints a "no changes" message, exit 0, nothing written; otherwise steps 3 to 5 above follow.
  - Actions 1 to 5: the prompt shows the current value in brackets as the default; empty Enter keeps it. For `kind` and `notes` the input `-` clears the field. `title` and `service` must stay non-empty. `criticality` is a numbered menu whose default is the current value.
  - Actions 6 and 9 (add): the same sub-dialog as the loops of `new` (type menu, `factor`, `role`, binding, rotation fields); `note` is asked only for `other`, where it is required, exactly as in `new`.
  - Actions 7 and 10 (replace): the user picks a method by its displayed index, then the same sub-dialog as for add runs; the old method is replaced as a whole.
  - Actions 8 and 11 (remove): the user picks a method by its displayed index and confirms "Delete the method? [y/N]".
  - The displayed lists of methods use the zero-based indexes of `show` and `validate`; accepted input is only the indexes shown. This is a deliberate exception to the one-based fixed-list menus, so that one number means the same thing everywhere. The list is shown again after each action.

**`new`**
- Parameters: `--service`, `--title`, `--criticality`, `--kind`, `--method` (repeatable), `--recovery` (repeatable). There is no `--description`.
- Format: `--method "password:storage=vault1,factor=first,role=main,label=pw-a,rotation_days=365,rotated=2025-06-01"`. Allowed keys: `storage`, `via`, `label`, `rotation_days`, `rotated`, and for `--method` also `factor`, `role`. Values contain no commas; `note` is set only via dialog or by editing the file. Command-line values are explicit names, not numbers.
- If `factor` is omitted in `--method`, it is taken from the table in 1.5 (for `other`: `first` if it is the first method of the record, otherwise `second`). If `role` is omitted, it is `alternative` when an earlier method of the same record (in command-line order, using its effective factor) has the same factor, otherwise `main`.
- Dialog for missing values: service (required), title, criticality (numbered, no default), kind (optional). Then the **sign-in method loop**:
  1. Show the numbered list of `auth_methods` types; the user enters a number (empty Enter ends the loop).
  2. Ask `factor` (numbered), default from the type table (rule for `other` as above).
  3. Ask `role` (numbered), default: `alternative` if the record already has a method with the same factor (effective factor), otherwise `main`.
  4. Ask for the binding per table 1.5: `storage` as a numbered vault menu with the default derived from criticality (`critical`→1, `useful`→2, `trivial`→3); `via` as an ID whose existence is checked at input time; `label` as non-empty text; `note` as non-empty text for `other`.
     - `passkey`: ask `storage` (numbered, Enter skips) and `label` (Enter skips); at least one must be given, otherwise ask again.
     - `hardware_key`: only `label`; no `storage` question and no rotation questions.
  5. For methods that have `storage`: optional `rotation_days` and `rotated` (input `today` substitutes today's date).
  6. Repeat.
- After the loop comes the question "add recovery methods?" (default: no). If yes, the same kind of loop with the numbered `recovery` types; no `factor` or `role` questions; `recovery_codes` asks `storage` and optional rotation fields; `sms` asks `label`; `account_recovery` asks `via`; `other` asks `note`.
- At the end a summary is shown with the confirmation "Create the record? [Y/n]".
- Input is validated immediately; invalid values are requested again.
- Created automatically: `created` = today, `status: active`, `recovery: []` when empty, `notes: ""`. `new` writes `factor` and `role` explicitly for every method in `auth_methods`.
- If the new record fails error-level checks (E codes), the file is not created.
- With `--no-input` and missing required parameters (`--service`, `--title`, `--criticality`): exit code 1.

**`archive ID [--reason TEXT] [--neutralized]`**
1. Refuse if the record is not found, already archived, or unreadable (E01).
2. The reason comes from `--reason`, otherwise it is asked for. Under `--no-input` it is required.
3. Question "Has the password been replaced with a placeholder and the record's secrets moved to vault3? [y/N]", or the flag `--neutralized`.
4. Changes: `status: archived`, block `archive {date: today, reason}`, `criticality: trivial`. If the previous criticality was not `trivial`, the literal text ` (previous criticality: X)` is appended to `reason`.
5. If the answer is "yes": all `storage` values in both sections become `vault3`, `label` is removed from `password`, `rotated` = today for the `password` method. Methods without `storage` (e.g. `hardware_key`, `sms`) are not touched.
6. The new file `<id>.archived.yaml` is written atomically, then `<id>.yaml` is deleted. If the process is interrupted between these steps, a duplicate remains, which E05 will show.
7. The `validate` report is printed, plus a separate block with warnings W04 to W08 concerning this record, as a list of remaining tasks.

**`delete ID [--confirm ID]`**
1. Refuse if the record is not found or the catalog contains unreadable files (references to the record being deleted cannot be ruled out).
2. Refuse while the record is referenced via `via` from other records of any status and section. The list of references is printed (ID, status, section, type).
3. Information: labels of this record that are shared with other records. A label is shared if the same label **value** appears in any method, of any type, in any section, of another record. For each case print: label, other record ID, section, method type.
4. Reminder to delete the secrets from the vaults (the tool does not do this).
5. Confirmation: in the normal mode the user retypes the ID. Under `--no-input` the parameter `--confirm ID` is required and must equal the ID; without it, exit code 1 and nothing is deleted.
6. The file is deleted, then the `validate` report is printed.

## 1.8. File handling

This section describes the plain-folder mode; the encrypted mode writes as specified in 2.8.

- Reading: UTF-8 (BOM allowed). The loader is built on `yaml.SafeLoader` (not `CSafeLoader`: it must work without libyaml), with duplicate key detection. Tags not supported by SafeLoader give E01.
- Writing: `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)`, `\n` line endings, no BOM.
- Atomicity: write to a temporary file `.<name>.tmp` in the same directory, then `os.replace`. Temporary files are excluded by the `*.tmp` rule in `.stignore` and ignored by the loader.
- Only files `<id>.yaml` and `<id>.archived.yaml` are read. Files and folders starting with a dot (`.stfolder`, `.stversions`) and `*.tmp` are ignored.
- No log is written to files. No temporary files outside the data catalog.

## 1.9. Stage 1 security constraints

- Secrets cannot enter the catalog: there is no field where they could be placed. Notes (`notes`, `note`) are also not intended for secrets; the README reminds about this. The removal of `description` and `ext` is deliberate: the catalog should hold as little extra detail as possible.
- The tool does not print record content other than the fields named in the commands, except on explicit request: `show` prints the whole record on request, and `edit` always prints a summary of its changes before writing.
- In the plain-folder mode the catalog is stored in plaintext: use test data only. Real data belongs in the encrypted mode (section 2).
- The project makes no network connections.

## 1.10. Testing and acceptance criteria

Framework: `unittest` from the standard library. All tests run in temporary directories (`tempfile`), do not touch real paths and do not use the network.

Required test sets:
1. **Validator:** one test per rule E01 to E14 and W01 to W08 (a record violating exactly that rule), plus a reference correct catalog with no messages. Additional cases: E10 for `hardware_key` without `label`; E10 for `recovery` `sms` without `label`; E14 for `storage` on `hardware_key`; E14 for invalid `factor`, invalid `role`, and `factor`/`role` inside `recovery`; W01 for `description`, `ext`, `required`; `recovery` `sms` with `label` is valid.
2. **Loader:** duplicate keys, unquoted dates, BOM, CRLF, Cyrillic, YAML traps (`no`, `on`, `1e3` in string fields); absent `role`/`factor` handled per 1.5 defaults.
3. **ID:** format, alphabet, slug handling (Cyrillic, spaces, empty), retry on collision (generator substitution).
4. **Writing:** write, read, compare round trip; key order of top-level and method keys; dates as quoted strings; no `.tmp` left after a successful write.
5. **`find` and `children`:** each filter and their combinations, empty result; method-level filters match within a single method; per-method output with `SECTION` and `TYPE` for label, via, storage and method filters (including a label shared between `auth_methods` and `recovery`); per-record output without method-level filters.
6. **`new`:** dialog via `input` substitution: numbered menus for types, vaults, criticality, factor, role; rejection of non-digit and out-of-range input; defaults (storage by criticality, factor by type, role by earlier methods, `other` rules); `passkey` with only storage, only label, both, neither (re-ask); `hardware_key` without storage question; Enter ends the loops; recovery loop with `sms`; refusal at confirmation; `--no-input` with `--method` including and excluding `factor`/`role` (defaults applied in command-line order); missing required parameters; refusal on E errors of the new record; no `--description` option.
7. **`archive`:** both `--neutralized` branches, appending the previous criticality in the literal English form, refusal for archived and unreadable records, warnings W04 to W08, atomicity (simulated failure between write and delete), methods without `storage` untouched.
8. **`delete`:** refusal on references from `auth_methods`, `recovery` and from archived records, refusal on unreadable files, confirmation by retyped ID (correct, incorrect), `--confirm ID` under `--no-input` (correct, missing, incorrect), shared labels shown with section and type (including a label shared between different method types and sections).
9. **Configuration:** priority of `--catalog`, environment variable, `.env`; quote and comment parsing; nonexistent directory.
10. **Dependencies:** a test that verifies that the sources import only the standard library and `yaml`, and `pyrage` only in `catalogtool/protect/age_cipher.py` (2.7).
11. **`show` and index base:** all fields of an active and of an archived record are shown (including the `archive` block and `notes`); method lines carry zero-based indexes per section in file order; empty section prints `(none)`; unknown top-level and method fields are shown; refusal for a missing and for an unreadable record; nothing is written (file bytes unchanged); the index in a `validate` message (`auth_methods[1]` for an error in the second method, `recovery[0]` for the first recovery method) equals the index shown by `show`.
12. **`edit`:** each scalar option; clearing `kind` and `notes` with an empty string; empty `--title`/`--service` and invalid `--criticality` (exit 2); `--add-method` and `--add-recovery` with `factor`/`role` defaults relative to the existing methods; `--replace-*` and `--remove-*` by original index, several in one command without index shift; N out of range, the same N twice, remove and replace of the same N (exit 2); replacement drops the old `note`; `other` without `note` via the command line refused; no option can change `id`, `status`, `created`, `schema_version`, `archive`; editing an archived record keeps its `archive` block and prints the expected W codes; unknown top-level and method fields preserved; file name unchanged; key order of 1.5 and quoted dates; refusal on E errors of the edited record (for example `via` to a missing ID) writes nothing; the confirmation (yes, no, `--no-input`); no change parameter under `--no-input` (exit 2); missing and unreadable record (exit 1); the `validate` report printed after success; atomicity (simulated failure leaves the original file). Dialog tests with `input` substitution: every menu action 1 to 11; empty Enter keeps the default; `-` clears `kind` and `notes`; `title` and `service` cannot be emptied; method picked by displayed index, invalid and out-of-range input re-asked; remove asks for confirmation; finishing without changes writes nothing; the final summary and confirmation.

Acceptance criteria: all tests pass; `python -m compileall` reports no errors; an end-to-end scenario in a temporary directory (create three linked records, `validate`, `children`, `show`, `edit` a field and a method, archive the parent, get W08, remove the reference, delete the record) works; a simulated catalog with all violations yields the expected set of codes.

## 1.11. Assumptions to confirm

1. Semantics of "neutralized" at archiving (1.7): confirming it means both moving all of the record's secrets to `vault3` and replacing the password.
2. Unknown fields produce warning W01, not an error, for the sake of schema extensibility.
3. `delete` refuses when unreadable files exist (safer, but requires fixing them first).
4. Python version: 3.9 or higher (to be verified on all devices). Installing PyYAML in Termux must be verified in practice; the required packages and the installation method are not asserted here. Environments: [Python](https://www.python.org/), [Termux](https://github.com/termux/termux-app) ([F-Droid](https://f-droid.org/packages/com.termux/)), synchronization with [Syncthing-Fork](https://github.com/Catfriend1/syncthing-android) ([F-Droid](https://f-droid.org/packages/com.github.catfriend1.syncthingandroid/)), editing on the phone e.g. with [Markor](https://github.com/gsantner/markor) ([F-Droid](https://f-droid.org/packages/net.gsantner.markor/)).
5. `factor`/`role` are stored and validated only; their analytical meaning (single points of failure, alternatives) is a stage 3 topic.
6. Label sharing by value (any type, any section) can produce false matches if the user reuses one label for two different objects; labels are assigned by the user.
7. Method indexes are zero-based everywhere (the bracket notation of `validate` messages, `show`, `edit`). The specification of revision 2 did not state the base; if the implementation currently prints one-based indexes in `validate` messages, it is changed to zero-based in this revision.
8. `edit` replaces a method as a whole, so a replaced method's `note` (if any) is not carried over; the change summary shows this before confirmation. The schema allows `note` on any method (1.5), but only `other` requires it, and `new` and `edit` ask for it only for `other`; for other types it can be set only by editing a plain-folder file by hand.
9. `edit` preserves unknown fields (W01) of the record and of methods that are not replaced. Whether `archive` and `new` do the same is not specified here; the implementation reports how `archive` treats unknown fields, and `archive` is not changed in this revision.

---

# 2. Stage 2: encryption, protection and access

## 2.1. Purpose and scope

Stage 2 adds an **encrypted mode**: the whole catalog is stored on disk as one encrypted file, and the decrypted catalog exists only in the memory of the running process. The plain-folder mode of section 1 stays as it is (fictional test data, and a way back to a virtual-disk setup). How copies of the file are exchanged between devices, backups, and merging of diverging copies are **outside the project**: the tool works with one file and does not know how the user moves it.

**Out of scope of stage 2:** analytics and graph export (stage 3), KeePass import (stage 4), hardware keys, separate keys for scripts, scripts that run without a typed passphrase, editing in an external editor in the encrypted mode (the `edit` command is used), a `backup` command, detection of replaced, older or conflicting copies of the file, a `keyring` or any other secret store.

## 2.2. Accepted decisions

| Area | Decision |
|---|---|
| Model | One encrypted file; inside it one JSON document (2.6) |
| Cipher | [age](https://github.com/FiloSottile/age) in passphrase mode (scrypt), through [pyrage](https://github.com/woodruffw/pyrage) ([PyPI](https://pypi.org/project/pyrage/)). The `age` binary is not needed by the tool; it is only the reference tool for recovery (2.11) |
| Key | The passphrase only. No key file, no key in `.env`, in the environment, in arguments or on standard input |
| Plaintext | Only in process memory. No decrypted temporary files. Deliberate exceptions: the plain-folder mode and `decrypt-catalog` |
| Modes | Folder or encrypted file, chosen by the type of the path given in `--catalog`, `CATALOG_DIR` or `.env` (2.4) |
| Editing | The `edit` command (1.7); no external editor in the encrypted mode |
| Scripts | The same passphrase at every start; an optional session (`shell`) with a 7-minute inactivity timeout |
| Previous generation | One file `<name>.prev`, refreshed once per session (2.8) |
| Passphrase change | `change-passphrase`; the previous generation is kept (2.9) |
| Isolation | All protection code is in the package `protect/`; `pyrage` is imported in exactly one file; the plain-folder mode works without `pyrage` |
| Synchronization, backups | Outside the project. There is no `backup` command |

## 2.3. Threat model and assumptions

**In the model:** malware that reads files on disk; leak or loss of a copy of the file; loss of a device; network attacks (the tool makes no network connections).

**Out of the model:** malware that is active while the passphrase is typed or while the catalog is in memory (keylogger, reading the process memory); the swap file and hibernation of the operating system; a targeted intrusion. Python does not guarantee that memory is wiped: on exit and on timeout the references are dropped, the bytes are not overwritten. This is an accepted risk.

**Strength:** the file can be attacked offline, so its strength is the strength of the passphrase. scrypt slows guessing down but does not replace length. The catalog holds no secrets (1.9): a leak reveals the map of the user's accounts, not access to them.

**No assumption is made about the protection of the device.** The protection of the catalog does not depend on encryption of the device storage or on the screen lock. Consequence: the plain-folder mode and `decrypt-catalog` write plaintext to storage that may be unencrypted; with real data they must not be used on Android (2.11).

## 2.4. Modes and path

The priority of the path sources is the one of 1.3 (`--catalog`, then `CATALOG_DIR`, then `.env`). The path may be a folder or a file.

- **Folder:** the plain-folder mode of section 1. Every run prints one warning line that the catalog is stored in plaintext.
- **File:** the encrypted mode. Before the passphrase is asked, the tool checks that the path exists, that it is a regular file, and that its content begins with the line `age-encryption.org/v1` (binary age format; the armored format is not accepted). Otherwise the error "not an encrypted catalog" is printed, the passphrase is **not** requested, exit code 1. The header is used only to validate the path, not to choose a protection method.
- **Path does not exist:** error, nothing is created. Exceptions: `encrypt-catalog` creates its destination file; `decrypt-catalog` needs an existing empty destination folder (2.9).
- The file may be opened by any name. The previous generation (2.8) is a normal encrypted file and can be opened with `--catalog` too.

## 2.5. Passphrase

- The only secret. It is requested only interactively (`getpass`, no echo) at every run of a command and at the start of a session. `--no-input` does not remove the request. It is never taken from arguments, the environment, files or standard input. If there is no terminal: exit code 1.
- When a passphrase is created or changed it is entered twice and the entries must match. Hard minimum: 20 characters (shorter is rejected and asked again). Warnings without refusal: fewer than 6 words (separators: space, hyphen); non-ASCII characters (ASCII is recommended, so the phrase does not depend on keyboard layouts and Unicode forms); leading or trailing whitespace. The passphrase is not normalized and not trimmed.
- It is not stored in the catalog, in KeePass or anywhere in digital form together with the catalog. A spare copy only offline (for example on paper).
- The number of attempts is not limited. The passphrase never appears in messages, tracebacks or logs.
- Wrong passphrase and a damaged file are not distinguished: the message is "wrong passphrase or damaged file", exit code 1, nothing else is printed.

## 2.6. File format

The file is age (passphrase mode). Inside is one UTF-8 JSON document: `{"format": 1, "files": {"<name>": "<YAML text>"}}`. Names are the record file names of 1.2 (`<id>.yaml`, `<id>.archived.yaml`).

Reading rules: duplicate JSON keys are rejected; `format` other than 1 is an error; all values must be strings; every name must be a record file name (the same check the folder loader uses to recognize a record) and must contain no `/`, `\`, `..`, NUL and no leading dot; otherwise an open error. Writing rules: `json.dumps(..., sort_keys=True, ensure_ascii=False, separators=(",", ":"))`, UTF-8. The size is not limited.

## 2.7. Code structure

The difference between the modes lies entirely inside the storage layer. `commands`, `records`, `validate`, `graph`, `model` do not know the mode and import no cryptography.

**Interface `Store`** (`store.py`), at least: `names()`, `read(name)`, `write(name, text)`, `delete(name)`, `commit()`, `close()`; and `open_store(path)`, which chooses the implementation by 2.4.
- `FolderStore` (in `store.py`): the behavior of 1.8; changes take effect immediately; `commit()` does nothing.
- `EncryptedStore` (`protect/encrypted_store.py`): reads everything into memory on open; `write` and `delete` change memory only; `commit()` writes to disk (2.8); `close()` drops the catalog and the passphrase from memory.

Commands call `commit()` once at the end of a successful operation, before the `validate` report. Multi-step operations (for example `archive`: write, then delete) are atomic in the encrypted mode because nothing reaches the disk before `commit()`.

**Package `catalogtool/protect/`:**

| File | Content |
|---|---|
| `container.py` | JSON container: files to bytes and back, the checks of 2.6 |
| `cipher.py` | The cipher interface: `encrypt(data, passphrase) -> bytes`, `decrypt(data, passphrase) -> bytes`, an exception `DecryptionError`, and the attribute `magic` (the file header of 2.4) |
| `age_cipher.py` | The **only** file that imports `pyrage`; the import is lazy (inside functions), so the plain-folder mode works without `pyrage` |
| `passphrase.py` | Requesting the passphrase (`getpass`), the rules of 2.5 |
| `encrypted_store.py` | `EncryptedStore`, the write procedure of 2.8 |
| `session.py` | The `shell` session and the timer (2.10) |
| `ops.py` | The commands `encrypt-catalog`, `decrypt-catalog`, `change-passphrase` (2.9) |

The cipher and the source of the passphrase are passed in from outside (substitutable in tests). Dependencies: standard library, PyYAML, `pyrage` (only in `age_cipher.py`).

## 2.8. Writing and the previous generation

`commit()` in the encrypted mode:

1. Build the JSON in memory, encrypt it, write it to a temporary file `.<name>.tmp` next to the catalog file, then `flush` and `fsync` (if the platform does not support `fsync`, continue).
2. Read the temporary file back, decrypt it with the passphrase held in memory and compare with the bytes that were meant to be written. On a mismatch or an error: delete the temporary file, report an error; the working file is not touched.
3. If the previous generation has not yet been refreshed in this session: write exactly the bytes that were read and successfully decrypted when the catalog was opened to `.<name>.prev.tmp`, then `os.replace` it to `<name>.prev` (for example `catalog.age.prev`). On an error stop before step 4. If there was no working file (`encrypt-catalog`), this step is skipped.
4. `os.replace` the temporary file over the working file.

A **session** is one run of a command, or, in `shell`, the time from opening the catalog until exit or timeout. `<name>.prev` holds the state at the start of a session; it is not a backup (it lies next to the working file). If `os.replace` fails (for example a file locked on Windows), the temporary file is deleted, an error is reported, and in `shell` the in-memory state is discarded and reloaded from disk.

The check of step 2 catches a truncated or damaged file. It does not catch wrong data (that is the job of `validate`) or damage that happens later. No check is made that the file was changed by someone else since it was opened (diverging copies are outside the project).

**Time** (measured on a phone, sample about 4 KB): one encryption or decryption takes about 1.4 s, so a command that writes takes about 4 to 5 s.

## 2.9. Commands

The commands of 1.7 behave as before. In the encrypted mode the passphrase request precedes them (2.5). Errors of opening: "wrong passphrase or damaged file" (2.5), "not an encrypted catalog" (2.4); exit code 1. New commands:

**`encrypt-catalog SRC_DIR DST_FILE`** (paths are arguments; `--catalog` is ignored)
1. Run the `validate` of the plain-folder catalog `SRC_DIR`; errors (E codes) stop the command, warnings are shown. Unreadable files are errors.
2. Refuse if `DST_FILE` exists.
3. Ask for the new passphrase (2.5).
4. Only the record files go into the container; other files of the folder are not touched.
5. Write by 2.8 and verify: decrypt and compare every file with the content in the folder.
6. In the normal mode, if at least one record file was included, offer to delete the source record files: the user types the word `delete` to confirm (anything else keeps them). Only the included record files are deleted; the folder is removed only if it is empty afterwards. Under `--no-input` nothing is offered or deleted.
7. Print a reminder: deleting does not erase data on SSD and flash storage, and copies elsewhere remain.

An **empty source folder** is the way to create a new empty encrypted catalog (there is no `init` command).

**`decrypt-catalog SRC_FILE DST_DIR`**
1. `DST_DIR` must exist and be empty, otherwise refuse.
2. Ask for the passphrase, then require the user to type the word `decrypt` (always interactive; `--no-input` does not bypass it; no terminal: exit code 1). Print a warning that plaintext will be written to disk.
3. Write the files by the rules of 1.8. `SRC_FILE` is not changed.

**`change-passphrase`**
1. Open the catalog with the current passphrase; ask for the new one (2.5).
2. Write by 2.8 with the new passphrase (the check decrypts with the new one).
3. `<name>.prev` is **not** deleted: after the change it holds the state before the change, encrypted with the **old** passphrase, so it can still be opened with the old passphrase. A later save in a new session replaces it with a state encrypted with the new passphrase.
4. Print a reminder: if the old passphrase was compromised, `<name>.prev` and every other old copy of the file stay readable with it.

**`shell`**: see 2.10.

## 2.10. Session `shell`

Opens the catalog once (one passphrase) and then reads commands in the command-line syntax of 1.7 (without `--catalog`), executing them in the same process. It accepts the commands of 1.7 and `change-passphrase`; it does not accept `encrypt-catalog`, `decrypt-catalog` and `shell`. Exit: `exit`, `quit`, Ctrl+D. In the plain-folder mode it works without a passphrase.

**Timeout: 7 minutes of inactivity** (a constant in the code, `SESSION_TIMEOUT_SECONDS = 420` in `protect/session.py`). On expiry the catalog and the passphrase are dropped from memory; the next command asks for the passphrase again and opens the catalog again (a new session, 2.8). The timer (`threading.Timer`, standard library, the same on Windows, Linux and Termux) is held while a command runs and restarted after it. After a failed write the in-memory state is discarded and reloaded from disk.

> Amended by stage 3 (3.12): the list of commands accepted by `shell`, the re-entry of the passphrase for `export-graph` and `decrypt-catalog`, and the shell form of `decrypt-catalog`. The constant `SESSION_TIMEOUT_SECONDS` now lives in `settings.py` (3.4) and stays importable from `protect/session.py`.

## 2.11. Operating rules and scenarios

- **Creating a catalog:** make an empty folder, run `encrypt-catalog` on it, then work with the resulting file.
- **Copies and backups:** the project makes no backups and does not move files. The user keeps at least one copy of the encrypted file off the main device and the passphrase offline. The encrypted file may be placed anywhere, including cloud storage, provided the passphrase is strong.
- **`.prev` and temporary files:** `<name>.prev` lies next to the working file; the tool deletes `*.tmp` itself. If a synchronization tool picks up the folder, `*.tmp` should be excluded (as in 1.3).
- **Conflicting copies:** the tool neither looks for nor uses them; the user chooses (any copy can be opened with `--catalog`). Replacing the file with an older valid version is not detected. Without the passphrase nobody can create a file that the tool accepts: a substituted file gives an open error.
- **Console and history:** command output reaches the terminal history; values given as command-line options (for example the `--title` or `--notes` options of `edit`) reach the shell history, so the dialog is preferred for anything sensitive. The swap file and hibernation of Windows should be encrypted with operating system means (outside the project). On Android the on-screen keyboard is outside the control of the tool; a keyboard without cloud features is preferable for the passphrase.
- **Android:** do not use the plain-folder mode or `decrypt-catalog` with real data (2.3).

| Scenario | What happens and what to do |
|---|---|
| Lost device | The file is encrypted; the passphrase protects it. If the passphrase may be compromised, run `change-passphrase` elsewhere; copies of the old file on other devices stay readable with the old passphrase |
| Compromised device (malware) | Reading the file from disk gives nothing. Intercepting the passphrase or reading memory is outside the model (2.3) |
| Lost passphrase | Cannot be recovered; this is deliberate. Only the offline copy helps |
| Damaged file | Use `<name>.prev` (after a passphrase change it opens with the old passphrase) or the user's own copy. The reference tool `age` can decrypt the file too (`age -d`) |
| Mistake while editing | `<name>.prev` holds the state at the start of the session; replace the working file with it by hand. Do it right away: a save in a new session overwrites `<name>.prev` |
| Old passphrase compromised after a change | `<name>.prev` and all copies of the old file open with it; delete `<name>.prev` by hand if needed |

## 2.12. Verified compatibility

**Verified in practice:** Python and PyYAML in Termux; `pyrage` in Termux (installation, encryption, decryption, about 1.44 s per operation); `os.replace` over an existing file in Android shared storage; a file produced by `pyrage` on a PC opens on Android and the other way round; a file produced by this scheme decrypts with the reference `age` binary.

**Not verified (to clarify before or during implementation):** the versions of `pyrage` (record the output of `pip show pyrage` on each device in the README); which PC operating system took part in the checks; `os.fsync` in Android shared storage; `getpass` without echo in Termux. The `age` binary in Termux was not checked and is not needed.

## 2.13. Testing and acceptance

`unittest`, temporary directories, no network. Most tests use a fast substitute cipher (a reversible toy transformation with the same `magic`) and a substituted passphrase source; the real `pyrage` is used in a few tests (each operation takes about 1.4 s on a phone) that are skipped when `pyrage` is not installed.

1. **Container:** round trip; duplicate JSON keys; invalid names (`../x`, `a/b`, `.x`, not a record file name); format version; non-string values.
2. **Passphrase:** hard minimum of 20 characters; the three warnings (fewer than 6 words, non-ASCII, whitespace at the ends) without refusal; mismatch of the two entries; the passphrase never appears in output or messages.
3. **Path:** folder, file, nonexistent path, empty file, file without the age header, armored file; with a wrong header the passphrase source is never called.
4. **Writing:** the order of 2.8 (check the sequence of file operations); a failed check leaves the working file intact and no `.tmp` behind; `<name>.prev` is refreshed once per session and built from the bytes read at open; a failed write of `<name>.prev` stops the commit; multi-step operations are atomic.
5. **Open errors:** wrong passphrase and a damaged file give exit code 1 and print nothing of the content.
6. **Commands:** `encrypt-catalog` (E errors stop, existing destination refused, verification, offer of deletion with the word `delete`, only included files deleted, the folder removed only when empty, empty source folder gives an empty catalog, no offer under `--no-input`); `decrypt-catalog` (non-empty or missing folder refused, the word `decrypt`, not bypassed by `--no-input`); `change-passphrase` (the new passphrase opens, the old one does not, `<name>.prev` stays and opens with the old one); `shell` (timeout through a substituted clock, not firing while a command runs, passphrase asked again after expiry, reload after a failed write, refused commands).
7. **Both modes:** all stage 1 tests pass unchanged in the plain-folder mode; the tests of the commands (sets 5 to 8, 11 and 12 of 1.10) also run against `EncryptedStore` with the substitute cipher.
8. **Dependencies:** the test of 1.10 (set 10); the plain-folder mode works with `pyrage` missing.
9. **No plaintext on disk:** after operations in the encrypted mode no file in the catalog folder or the temporary directory contains a known marker string (except in the `decrypt-catalog` tests).

Acceptance: all tests pass; `python -m compileall` reports no errors; an end-to-end scenario in the encrypted mode (empty folder, `encrypt-catalog`, create three linked records, `edit`, `show`, `change-passphrase`, `shell` with a simulated timeout, `encrypt-catalog` and `decrypt-catalog` round trip) gives the same catalog.

## 2.14. Changes to stage 1 code

**Changes:** `store.py` (the `Store` interface, `FolderStore`, `open_store`), `commands.py` (use the store object, call `commit()`), `config.py` (the path may be a file), `catalog.py` (new subcommands and wiring), the new package `protect/`, `tests/`, `requirements.txt` (add `pyrage`), `.env.example` (a comment that the path may be a file), `README.md` (modes, passphrase rules, operating rules and scenarios, installation of `pyrage`, the open items of 2.12).

**Unchanged** (stage 3 only adds code to `model.py` and `graph.py` without changing existing behavior, see 3.15): `model.py`, `records.py`, `validate.py` (including W03, which cannot arise in the encrypted mode because the container holds only valid names), `graph.py`; the record format, codes E and W, behavior of all commands of 1.7 in the plain-folder mode; the `*.tmp` rule and the `.env` handling of 1.3; the principle of no logs and no temporary files outside the data catalog.

## 2.15. Confirmed assumptions

1. The threat model and its boundaries (2.3): keyloggers and memory reading are out of the model; the protection does not depend on device encryption or screen lock.
2. The container is JSON with `format: 1` (2.6); the format has no protection against replacing the file with an older valid version.
3. `<name>.prev` semantics: one file, refreshed once per session, built from the bytes read at open, kept after a passphrase change (2.8, 2.9).
4. `--no-input` never bypasses the passphrase request or the word `decrypt`.
5. The confirmation words are `delete` and `decrypt`, in lower case.
6. No check for changes made by someone else between open and write (2.8).
7. A new catalog is created through `encrypt-catalog` on an empty folder; there is no `init`.

---

# 3. Stage 3: analytics and graph export

## 3.1. Purpose and scope

Stage 3 adds read-only analytics over the catalog and an export of the dependency graph for [Obsidian](https://obsidian.md/). Everything is computed on the in-memory snapshot given by the `Store` (2.7); nothing is written, except by `export-graph` (3.10) and `decrypt-catalog` (2.9).

**In scope:** the command `report NAME` with seven reports (3.7), the command `audit` with eight checks (3.8), the command `export-graph` with `--clean` (3.10, 3.11), the module `settings.py` (3.4), additions to `model.py` and `graph.py` (3.5), the shared filter layer (3.6), the amendment of `shell` (3.12).

**Out of scope of stage 3:** KeePass import (stage 4); change history; the option `--sections` of the graph export (the graph always contains the `via` links of both sections); settings in `.env` (all tunable values are constants in code); automatic fixes; writing reports or audit results to files; changes to the record schema; editing or backdating `created` (it stays the date of the record in the catalog, see 3.16); further audit checks (the weakness of `sms` and `code_delivery` as a second factor is not a separate check: it is covered by A02 and A04).

## 3.2. Accepted decisions

| Area | Decision |
|---|---|
| Commands | `report NAME [filters]`, `audit [--details CODES] [--strict]`, `export-graph [--clean] DST_DIR` |
| Read-only | `report` and `audit` never write, never call `commit()`, never create `<n>.prev`, print only to the terminal |
| Filters | Every report accepts the filters of `find` (3.6); `audit` accepts none |
| Statuses | `OK`, `WARNING`, `ALERT`; in all outputs sorted `OK`, `WARNING`, `ALERT`, so that `ALERT` is at the bottom and survives console truncation |
| Archive | Archived records are not checked by `audit`; the exception is A04 (3.8) |
| Factor and role | Values absent in a file are taken from the defaults of 1.5 and marked `*` in output; an undefined factor is shown as `?` (3.5) |
| Date `created` | Stays the date of the record in the catalog (documented in the README), not editable |
| Settings | Constants in `settings.py`; no `.env` keys are added |
| Graph | An Obsidian vault folder `Obsidian_chart` created inside `DST_DIR`; plaintext, confirmed by the word `export` |
| Removal of the graph | `export-graph --clean DST_DIR` removes only `DST_DIR/Obsidian_chart`, only with the marker, with best-effort overwriting |
| `shell` | Accepts `report`, `audit`, `export-graph`, `decrypt-catalog`; the last two ask for the passphrase again instead of a confirmation word (3.12) |

## 3.3. Structure

New files in `catalogtool/`:

| File | Content |
|---|---|
| `settings.py` | Constants (3.4); imports nothing |
| `filters.py` | The shared filter layer of `find` and `report` (3.6) |
| `analytics.py` | The `report` command: table output, the seven reports (3.7) |
| `audit.py` | The `audit` command: findings, checks A01 to A08 (3.8) |
| `export_graph.py` | `export-graph`: building the Markdown files, writing, `--clean` (3.10, 3.11) |

`analytics.py` and `audit.py` do not touch the filesystem and import no cryptography: they receive records from the store. `export_graph.py` writes only below `DST_DIR` and never touches catalog files. The rule of 1.3 stays: catalog files are accessed only through `store.py`.

## 3.4. Settings

All tunable constants live in `catalogtool/settings.py`. They are plain module-level constants, not read from `.env`, the environment or arguments. If a value is ever made configurable, only this file changes.

| Constant | Value |
|---|---|
| `SESSION_TIMEOUT_SECONDS` | 420 (2.10) |
| `PASSPHRASE_MIN_LENGTH` | 20 (2.5) |
| `PASSPHRASE_WARN_WORDS` | 6 (2.5, warning for fewer words) |
| `A08_MAX_DEPENDENTS` | `{"critical": 10, "useful": 20, "trivial": None}` (`None` means no limit) |
| `EXPORT_DIR_NAME` | `"Obsidian_chart"` |
| `EXPORT_MARKER_NAME` | `".catalog-graph"` |
| `DECRYPT_DIR_NAME` | `"Catalog_decrypted"` (shell form of `decrypt-catalog`, 3.12) |

`protect/session.py` and `protect/passphrase.py` import their values from `settings.py`; `SESSION_TIMEOUT_SECONDS` stays importable from `protect/session.py`.

## 3.5. Additions to `model.py` and `graph.py`

**`model.py`** (existing content unchanged):
- `CRITICALITY_RANK = {"trivial": 1, "useful": 2, "critical": 3}` and `VAULT_RANK = {"vault3": 1, "vault2": 2, "vault1": 3}`. A vault is "required" for a criticality when the ranks are equal (`critical` needs `vault1`, `useful` `vault2`, `trivial` `vault3`). A vault with a lower rank than the criticality is **below** the required level, with a higher rank it is **above**. There is no separate mapping table.
- `effective_factor(method)` for a method of `auth_methods`: returns `(value, source)`. If `factor` is present in the file: `(value, "file")`. If absent: the default factor of the type table in 1.5 with `"default"`; for `other` without `factor`: `(None, "unknown")`.
- `effective_role(method)`: `(value, "file")` or `("main", "default")` when `role` is absent (1.5).
- Display rule used by all outputs: a value from `default` is printed with a trailing `*` (`second*`), an unknown value as `?`.

**`graph.py`** (names are indicative, the behavior is binding; all functions are pure, take no filesystem, and are iterative, not recursive):
- an edge list over readable records, both sections: `(child_id, section, index, method_type, parent_id)` for every method with `via` (existence of the parent is not required here);
- `dependents(edges, nodes)`: for every node the set of node IDs that depend on it directly or transitively (follow edges from parent to child). Only edges whose both ends are in `nodes` count. A node is never in its own set, also not in a cycle;
- `cycle_groups(edges, nodes)`: the strongly connected groups of size 2 or more (every member reachable from every other member), each as a sorted list of IDs, the list of groups sorted. A ring of five records is one group.

## 3.6. Shared filters and record scope

The filters of `find` (1.7) move into one shared layer, `filters.py`, used by `find` and by `report`. The behavior and the output of `find` do not change.

- Record-level filters: `--status`, `--criticality`, `--kind`, `--service`, `--text`. Method-level filters: `--method`, `--label`, `--via`, `--storage`. All combine with AND; a method matches only if it satisfies all given method-level filters at once.
- **Method-based reports** (`vaults`, `sms`, `phones`, `count --by method-type|storage`): the method-level filters select **methods**; the record-level filters select records.
- **All other reports:** the method-level filters select **records** that have at least one method satisfying all of them at once.
- Reports include every status unless `--status` is given.
- Unreadable records (E01) are skipped by every report and by `audit`; the output starts with the line `unreadable records skipped: N` (in `report` only when N is greater than 0, in `audit` always).
- "Today" is the local date `datetime.date.today()`, replaceable in tests.

## 3.7. `report`

`report NAME [options] [filters]`. Output is a table: a header line, then rows; columns are separated by ` | ` and padded to the widest cell; values are never truncated; an empty value is `-`; dates are `YYYY-MM-DD`; IDs sort as strings. An empty result prints a "nothing found" message with exit code 0. Invalid parameters give exit code 2, a refusal or an unusable catalog exit code 1. The exact wording of messages is implementation-defined.

| Name | Options | Columns |
|---|---|---|
| `count` | `--by service\|kind\|status\|criticality\|method-type\|storage` (required) | `VALUE \| COUNT` |
| `created` | `--created-before D`, `--created-after D`, `--order oldest-first\|newest-first` | `ID \| CRITICALITY \| CREATED \| AGE_DAYS \| TITLE` |
| `auth-methods` | `--order most-first\|fewest-first` | `ID \| CRITICALITY \| COUNT \| TYPES` |
| `recovery` | exactly one of `--has`, `--none`; `--type TYPE` (only with `--has`) | `ID \| CRITICALITY \| TYPES` |
| `vaults` | `--method TYPE` (default `password`) | `ID \| CRITICALITY \| VAULT \| TYPE \| LABEL \| ROTATED \| ROTATION_DAYS` |
| `sms` | (`--label X` is the phone) | `LABEL \| ID \| CRITICALITY \| SECTION \| FACTOR \| ROLE` |
| `phones` | none | `LABEL \| RECORDS \| CRITICAL \| USEFUL \| TRIVIAL` |

**`count`.** Rows sorted by `COUNT` descending, ties by value ascending. A record without `kind` counts under `(no kind)`. `method-type` counts the methods of both sections by type; `storage` counts the methods that have `storage`, by vault. For `service` and `kind` a line is printed before the table: values are counted exactly as written, so the result depends on the user spelling them consistently (no normalization, no duplicate detection). A final line `total: N`.

**`created`.** `--created-before D` and `--created-after D` are **strict** (`created < D`, `created > D`) and can be combined; without either, all records are listed. `D` is an ISO date, otherwise exit code 2. `AGE_DAYS` is today minus `created`. Default order `oldest-first`; ties by ID. The help text says that `created` is the date of the record in the catalog (3.16).

**`auth-methods`.** `COUNT` is the number of items in `auth_methods`; `TYPES` is the comma-separated list (no spaces) of the type names exactly as stored (`password,sms,totp`), in file order, repeats repeated (`password,password,totp`); an empty section prints `(none)`. Order by `COUNT`: default `most-first`, ties by ID. The criticality category is chosen with the record-level filter `--criticality`.

**`recovery`.** `--has`: records with at least one `recovery` method (`TYPES` lists the recovery types); `--none`: the key is absent or the list is empty (`TYPES` is `(none)`). `--type TYPE` keeps records having a recovery method of that type. `--has` and `--none` together, neither, or `--type` with `--none`: exit code 2. Sorted by ID.

**`vaults`.** One row per method that has `storage`, in both sections, of the type given by `--method` (a type that cannot have `storage`, that is `hardware_key`, gives exit code 2). Sorted by vault (`vault1`, `vault2`, `vault3`), then ID, then section (`auth_methods` first), then position.

**`sms`.** One row per `sms` method, both sections, sorted by `LABEL`, then ID, section, position. `FACTOR` and `ROLE` are shown only for `auth_methods` methods (effective values with `*` or `?`, 3.5), `-` for `recovery`; they are output only and take no part in any analysis. The option `--method` is not accepted (exit code 2). The help text states that `--label` is the identifier of the phone: the catalog stores no phone numbers.

**`phones`.** Groups the `sms` methods by `label`; `RECORDS` is the number of **distinct records** (a record with `sms` in both sections counts once), `CRITICAL`, `USEFUL`, `TRIVIAL` split it by the criticality of the record. Sorted by `RECORDS` descending, ties by label. The option `--method` is not accepted. It shows what is exposed if a SIM is lost or intercepted; `--status active` restricts it to live accounts.

## 3.8. `audit`

`audit [--details CODE ...|all] [--strict]`. It checks the records against the security views of the user. It is not `validate`: it does not check the format and its codes (`A01` to `A08`) never mix with `E**` and `W**`.

**Scope.** Active readable records only. The first two lines are always `archived not checked: N` and `unreadable records skipped: N`. Without `--details` the output is the lines above, the table `CODE | CHECK | STATUS | FINDINGS` (`FINDINGS` is the number of findings) ordered `OK`, `WARNING`, `ALERT` (ties by code), and as the last line the summary `OK n, WARNING n, ALERT n`. With `--details` the table is replaced by one block per requested code (`all` means every code; an unknown code gives exit code 2), blocks in the same order, each block header `CODE CHECK STATUS`, then its findings with `WARNING` findings first and `ALERT` findings last, then the summary line last. Each finding carries its own status; the status of a check is the worst of its findings, `OK` when there are none. Exit code: 1 if any check is `ALERT`; with `--strict` also if any is `WARNING`; otherwise 0.

| Code | Check | Statuses |
|---|---|---|
| A01 | Critical record without `recovery` | OK, WARNING |
| A02 | Critical record without a main second factor | OK, WARNING, ALERT |
| A03 | Criticality against `storage` | OK, WARNING, ALERT |
| A04 | Criticality against the `via` parents | OK, WARNING, ALERT |
| A05 | Password label shared between records | OK, WARNING, ALERT |
| A06 | Overdue rotation | OK, WARNING |
| A07 | Dependency cycles | OK, WARNING, ALERT |
| A08 | Too many dependents | OK, WARNING |

**A01.** Active records with `criticality: critical` whose `recovery` is absent or empty. Finding status `WARNING`. Details: the record IDs.

**A02.** For active `critical` records. Let the first-factor methods be those with effective factor `first`. The record is **exempt** if it has at least one first-factor method and all of them are `sso` (the second factor is then the job of the provider). A `passkey` alone is not enough. Per record:
- `ALERT` if it is not exempt and has no method with effective factor `second` and effective role `main`;
- otherwise `WARNING` if any method, of any factor, has effective role `alternative` (every alternative way in is reported by design, so many warnings are expected);
- independently: methods of `auth_methods` whose `factor` or `role` is absent in the file (this includes `other` without `factor`) form the **suspicious block**, shown first in the details with the hint to add `factor` and `role` with `edit`; a record with such methods gets at least `WARNING`, never `ALERT` from this alone. The effective (default) values are used in the calculation above; an `other` without `factor` has an unknown factor and counts as neither first nor second.

Details per record: ID, which rule fired, the method indexes involved.

**A03.** Every method that has `storage`, in both sections, of active records. With the ranks of 3.5: `storage` rank below the criticality rank gives `ALERT` (higher criticality kept in a lower vault); `storage` rank above gives `WARNING` (lower criticality kept in a higher vault). Details: ID, section and index, type, criticality, storage, required vault.

**A04.** For every active record C and every method of C (both sections) with `via` P, where P exists and is readable: P's criticality rank lower than C's gives `ALERT`; higher gives `WARNING`; equal gives no finding. An archived P is compared by its stored criticality (normally `trivial`, so an active record depending on it is normally `ALERT`). Archived C are not checked. A `via` that points to a missing or unreadable record is skipped. No recursion is needed: if every pair is consistent, every chain is. Details: C and its criticality, P and its criticality, the method type (`sso`, `account_recovery`, `code_delivery`, ...), the section, the index, and the rank difference (critical to trivial is worse than critical to useful).

**A05.** Groups of `password` methods that have a `label`, over active records, by label value. A group with two or more distinct records is a finding: `ALERT` if any record of the group is `critical`, otherwise `WARNING`. The labels of `sms` and `hardware_key` methods are not considered (a shared phone or key is expected, see the `phones` report). Details: label, the records with their criticality. Assumption 6 of 1.11 (false matches) applies.

**A06.** Methods that have `storage`, `rotation_days` and `rotated`, in active records. `due = rotated + rotation_days days`; the method is overdue if `due < today` (strict). Finding status `WARNING`. Methods without the rotation data are not reported. Details: ID, type, `rotated`, `rotation_days`, `due`, days overdue.

**A07.** Cycles in the `via` graph over active readable records (`cycle_groups`, 3.5; edges with an archived or unreadable end are ignored). Each group is one finding: `ALERT` if any member is `critical`, otherwise `WARNING`. Details: the members and the edges inside the group (child, parent, method type, section). Meaning: the trust of the group has no root outside the group, and the weakest member decides the strength of all.

**A08.** For every active record with a limit in `A08_MAX_DEPENDENTS` for its criticality: the number of active records that depend on it directly or transitively (`dependents`, 3.5). A count **greater than** the limit gives `WARNING`. Details: ID, criticality, count, limit, and the breakdown `x critical, y useful, z trivial` of the dependents. The goal is diversification: one anchor account should not carry too many records.

## 3.9. Rules common to `report` and `audit`

- Read-only: no write, no `commit()`, no `<n>.prev`, no file output option; in the encrypted mode no plaintext reaches the disk. Output goes to the terminal only (the history of the terminal is a known risk, 2.11).
- Both commands work in both modes (2.4); in the encrypted mode the passphrase request precedes them (2.5); in `shell` they run in the open session (3.12).
- Console output must not crash on encoding (as in 1.7).
- Exit codes follow 1.7: 0 success, 1 error or refusal (for `audit` also ALERT), 2 invalid parameters.

## 3.10. `export-graph`

`export-graph DST_DIR` writes the dependency graph as Markdown files for an Obsidian vault. There is no default path.

1. `DST_DIR` must exist and be a directory (its content is not checked). The target folder is `DST_DIR/<EXPORT_DIR_NAME>`; if it already exists the command refuses (exit code 1) and points to `--clean`. These cheap checks come before the passphrase request.
2. In the encrypted mode the passphrase is requested (2.5). In the plain-folder mode there is no passphrase.
3. A warning is printed: the files are plaintext, they are a map of all accounts, they must not be put into a synchronized folder unless intended, and deletion does not erase data on SSD and flash storage.
4. The user types the word `export` (lower case). Always interactive: `--no-input` does not bypass it; without a terminal exit code 1; anything else aborts with exit code 1 and nothing is created. In `shell` the word is replaced by a repeated passphrase (3.12).
5. The folder `<EXPORT_DIR_NAME>` is created, then the empty marker file `<EXPORT_MARKER_NAME>`, then the files. Files are written directly (no temporary files), UTF-8, `\n`.
6. The count of files written and the path are printed.

**Files.** One file `<id>.md` per record, active and archived. For an unreadable record (E01) whose file name gives a valid ID the node is still written, with the tag `#unreadable`. If several files give one ID (E05), one node is written, from the active file when there is one. File content, nothing else (no front matter, no title, no notes, no storages, labels, phones or secrets):
- first line: the tags separated by a space: `#critical`, `#useful` or `#trivial` by criticality, plus `#archived` for an archived record; `#unreadable` alone for an unreadable one;
- if the record is a parent: an empty line, then one line `- [[child-id]]` for every record that references it via `via` in either section, **each child once**, sorted by ID. The `via` is stored in the child; the link is written in the parent so that the graph arrow goes from the parent to its children;
- a record without children and without parents has only the tag line.

Tags are written in the text, not in front matter. A `via` that points to a missing record is ignored. Records that depend on nothing and nothing depends on them appear as unlinked nodes. The tool does not create or change the `.obsidian` folder; the user may configure the graph colors in Obsidian (a note in the README).

## 3.11. `export-graph --clean DST_DIR`

Removes the folder `DST_DIR/<EXPORT_DIR_NAME>`; nothing else in `DST_DIR` is touched. It does not open the catalog and asks for no passphrase.

1. Refuse (exit code 1) if the folder does not exist, is a symbolic link, or does not contain the marker file `<EXPORT_MARKER_NAME>` (message: not an export folder, delete it manually).
2. Print a summary `N md files, M other files` (the marker is not counted) and the warning that the overwriting is best-effort: it is not guaranteed on SSD and flash storage and on journaling or copy-on-write file systems, and traces in Obsidian's own cache and in synchronization tools are not touched.
3. Ask "Delete? [y/N]"; under `--no-input` the flag `--yes` is required, otherwise exit code 1.
4. For every regular file: overwrite its whole length with random bytes (`os.urandom`, in chunks), flush and `fsync` (if supported), rename it to a random name in the same folder, delete it. Symbolic links are deleted without being followed. Folders are renamed to random names and removed bottom-up; the target folder goes last.
5. An error on one file does not stop the rest. The files that could not be processed are listed and the exit code is 1; otherwise 0.

## 3.12. `shell` amendment

This amends 2.9 and 2.10.

- `shell` accepts the commands of 1.7, `change-passphrase`, `report`, `audit`, `export-graph` (also with `--clean`) and `decrypt-catalog`. It still refuses `encrypt-catalog` and `shell`.
- **Re-entry of the passphrase.** Before `export-graph` (not `--clean`) and `decrypt-catalog` in `shell`, the passphrase is requested again (`getpass`, no echo) and compared in constant time (`hmac.compare_digest`) with the one held in memory; the catalog is not decrypted again. A mismatch refuses that command only (the session goes on, the number of attempts is not limited); without a terminal the command is refused. The confirmation words `export` and `decrypt` are **not** asked in `shell`; the warnings are still printed.
- **Shell form of `decrypt-catalog`:** `decrypt-catalog DST_DIR` (no `SRC_FILE`, the source is the open catalog). `DST_DIR` must exist (its content is not checked); the folder `DST_DIR/<DECRYPT_DIR_NAME>` is created and the record files are written into it by the rules of 1.8; if that folder exists the command refuses. No marker is written. The form outside `shell` (`decrypt-catalog SRC_FILE DST_DIR`, an empty existing `DST_DIR`, the word `decrypt`) does not change.
- In the plain-folder mode `export-graph` runs without a passphrase question (the warning and the word `export` stay), and `decrypt-catalog` refuses (the catalog is not encrypted).
- The inactivity timer is held while a command runs (2.10), including the prompts above.

## 3.13. Security constraints and facts

- `report` and `audit` print what the commands name, to the terminal only. The output reaches the terminal history; the user chooses what to run.
- The exported graph reveals IDs (they contain the service slug), criticality tags and dependencies. It holds no titles, notes, storages, labels, phones or secrets. The IDs are an accepted residual leak.
- Obsidian is closed source and community plugins run with full rights; its own cache outside the vault folder is not controlled by this project and what it keeps after the folder is removed was **not verified**.
- Android: the export is not forbidden by the code. The README carries the same warning as for `decrypt-catalog` (not with real data on unencrypted storage); it is not tested there.
- **Verified by the user in practice:** in the user's version of Obsidian a parent file that contains `[[child]]` links draws an arrow from the parent to the children; tags written in the text appear as nodes, the arrows go from the notes to the tags, and tags are colored differently; Obsidian on Android can open such a folder.
- **Not verified:** the Obsidian cache traces above; the format of `.obsidian/graph.json` (the tool does not create it).

## 3.14. Testing and acceptance

`unittest`, temporary directories, fictional data only, no network. The tests of sets 5 to 9 also run against `EncryptedStore` with the substitute cipher of 2.13. The clock is substituted.

1. **Settings:** the constants exist with the values of 3.4; `settings.py` imports nothing; `protect/session.py` and `protect/passphrase.py` use them; `SESSION_TIMEOUT_SECONDS` is importable from `protect/session.py`.
2. **Model:** the rank tables; "below", "above" and "required" vault; `effective_factor` and `effective_role` for present, absent and `other` values, with their sources; the display marks `*` and `?`.
3. **Graph:** edges from both sections; `dependents` (chain, diamond counted once, self excluded, nodes filter); `cycle_groups` (2-cycle, 3-cycle, ring of 5, two separate groups, no group in a tree).
4. **Filters:** all existing `find` tests pass unchanged; the filters behave the same in `report`; method-level filters select methods in method-based reports and records elsewhere; unreadable records are skipped with the line of 3.6.
5. **Reports:** every report of 3.7: columns, sorting, ties, strict date bounds, both orders, invalid parameter combinations (exit 2), `(no kind)`, the spelling line, repeats in `TYPES`, `*` and `?` marks, distinct records in `phones`, empty results.
6. **Audit:** each check A01 to A08 with an `OK`, a `WARNING` and an `ALERT` case where its statuses allow it; all branches of A02 (exempt `sso`, `passkey` alone, alternative, suspicious block, default values); A03 for the methods of both sections; A04 in both directions, with an archived parent, with an archived child skipped; A05 with and without a critical record; A06 on the boundary day; A07 with a ring of 5; A08 on the boundary (limit and limit plus one) and the breakdown; the table, order, header lines, summary last, `--details` with several codes and `all`, unknown code, exit codes, `--strict`.
7. **Read-only:** file bytes unchanged; `commit()` never called (store spy); no `<n>.prev` created; in the encrypted mode no known marker string on disk.
8. **`export-graph`:** the file content of 3.10 exactly (tag line, each child once, `#archived`, `#unreadable`, no other text, no marker strings of titles, notes, labels); folder and marker created; refusal if the folder exists or `DST_DIR` is missing; the word `export` required and not bypassed by `--no-input`; abort on a wrong word; no terminal gives exit code 1; the passphrase is not requested when the cheap checks fail.
9. **`--clean`:** refusal without the marker, for a missing folder and for a symbolic link; the summary; the confirmation and `--yes` under `--no-input`; the sequence of operations (overwrite, rename, delete, spied); symbolic links not followed; a failure on one file is reported and the rest is processed; only the target folder disappears, `DST_DIR` and its other content stay.
10. **`shell`:** the accepted and the refused commands; the repeated passphrase (right, wrong, no terminal) and no word asked; the shell form of `decrypt-catalog` (folder created, existing folder refused, plain mode refused); `--clean` without the passphrase; the timer is held during the prompts.
11. **Both modes and dependencies:** all stage 1 and stage 2 tests pass unchanged; no new dependencies; `pyrage` is imported only in `age_cipher.py`; `analytics.py`, `audit.py` and `export_graph.py` import no cryptography.

Acceptance: all tests pass; `python -m compileall` reports no errors; an end-to-end scenario in a temporary directory (a fictional catalog with a cycle, a shared password label, an overdue rotation, a critical record without a second factor, an archived record; every report; `audit` with and without `--details`; `export-graph`, the files checked, `--clean`; the same in `shell` of the encrypted mode) gives the expected results.

## 3.15. Changes to code of stages 1 and 2

**Stage 1 code:** `model.py` (additions of 3.5), `graph.py` (additions of 3.5), `commands.py` and `catalog.py` (use of `filters.py`, new subcommands), the new files of 3.3, `tests/`.

**Stage 2 code:** `protect/session.py` and `protect/passphrase.py` (constants from `settings.py`), `protect/session.py` and `protect/ops.py` (the command registry of `shell`, the re-entry of the passphrase, the shell form of `decrypt-catalog`), `tests/`.

**README:** the new commands and options; the meaning of `created` (the date of the record in the catalog, not of the account); the checks A01 to A08 and what they mean; the warning that `export-graph` writes plaintext; the warning that `--clean` is best-effort and not guaranteed on SSD and flash storage; the note that the graph colors can be configured in Obsidian by the user; the settings table of 3.4; the `shell` amendment.

**Unchanged:** the record format, the codes E and W, `validate`, `records.py`, `store.py`, `config.py` and `.env`, the behavior of all commands of 1.7 and 2.9 outside `shell`, the `*.tmp` rule, the principle of no logs and no temporary files outside the data catalog.

## 3.16. Assumptions to confirm

1. A06 reports every overdue method as `WARNING` (the user accepted the check without naming the status).
2. `created` remains the date of the record; it is not editable and not backdated.
3. The form `decrypt-catalog SRC_FILE DST_DIR` outside `shell` is unchanged (an empty existing `DST_DIR`); only the shell form creates the subfolder `Catalog_decrypted`.
4. `export-graph --clean` under `--no-input` requires `--yes`.
5. `export-graph --clean` does not open the catalog and asks for no passphrase.
6. The definition of the exempt `sso`-only record in A02 (all first-factor methods are `sso`).
7. `report` and `audit` skip unreadable records and state it; a `via` that points to an unreadable record is skipped in A04.
8. The limits of A08 are exceeded when the count is **greater than** the limit.
9. `audit` takes no filters.
10. A04 includes an active record that depends on an archived parent.
