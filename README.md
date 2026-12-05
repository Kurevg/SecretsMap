# Account Catalog

A small command-line tool that keeps a **catalog of your accounts**: how you sign in to each one, where its secret lives, which account depends on which, and how you get back in if something is lost.

> **The catalog never stores secrets.** It stores metadata and links only: sign-in methods, the *name* of the vault that holds a secret, dependencies, recovery. There is no field for a password, a TOTP seed or a phone number.

**What you can do with it**

- keep one record per account and see the whole picture (`new`, `show`, `edit`, `find`, `children`);
- check the records for mistakes (`validate`) and for weak spots (`audit`);
- get statistics: how many accounts per service, which accounts use a given phone, what is stored in which vault (`report`);
- draw the dependency map of your accounts in [Obsidian](https://obsidian.md/) (`export-graph`);
- keep the whole catalog in **one encrypted file** that is never written to disk in plaintext (`encrypt-catalog`, `shell`).

Works on Windows, Linux and Android ([Termux](https://github.com/termux/termux-app)). Python and [PyYAML](https://github.com/yaml/pyyaml) are required; [pyrage](https://github.com/woodruffw/pyrage) is needed for the encrypted mode.

## ⚠️ Read this first

| What | Writes plaintext to disk? |
|---|---|
| Encrypted mode (the path is a **file**) | **No.** The catalog exists in plaintext only in the memory of the running program |
| Plain-folder mode (the path is a **folder**) | Yes. Use it with **fictional test data only** |
| `decrypt-catalog` | Yes. Writes every record as a plain YAML file |
| `export-graph` | Yes. Writes a map of all your accounts (IDs, criticality, dependencies) |

With real data use the encrypted mode, and do not use the plaintext commands on Android, where the storage may not be encrypted. All examples below use **fictional data**.

## Contents

- [Quick start](#quick-start)
- [Installation](#installation)
- [Configuration: where the catalog is](#configuration-where-the-catalog-is)
- [Two modes](#two-modes)
- [Commands at a glance](#commands-at-a-glance)
- [The sample catalog used in the examples](#the-sample-catalog-used-in-the-examples)
- [Working with records](#working-with-records): [new](#new--create-a-record) · [show](#show--print-a-record) · [edit](#edit--change-a-record) · [archive](#archive--retire-a-record) · [delete](#delete--remove-a-record)
- [Searching and checking](#searching-and-checking): [find](#find--search) · [children](#children--who-depends-on-this-account) · [validate](#validate--check-the-format)
- [Reports](#reports-report): [count](#report-count) · [created](#report-created) · [auth-methods](#report-auth-methods) · [recovery](#report-recovery) · [vaults](#report-vaults) · [sms](#report-sms) · [phones](#report-phones)
- [Audit](#audit-security-checks)
- [Graph for Obsidian](#graph-for-obsidian-export-graph)
- [Encrypted catalog commands](#encrypted-catalog-commands): [encrypt-catalog](#encrypt-catalog) · [decrypt-catalog](#decrypt-catalog) · [change-passphrase](#change-passphrase) · [shell](#shell--one-passphrase-many-commands)
- [Everyday recipes](#everyday-recipes)
- [Reference: the record](#reference-the-record)
- [Security notes](#security-notes)
- [Settings](#settings)
- [Development](#development)
- [License](#license)

---

## Quick start

```bash
# 1. Install (Python 3.9+ is required)
pip install PyYAML pyrage

# 2. Create a new, empty, encrypted catalog.
#    An empty folder is the starting point; the tool asks for a NEW passphrase twice.
mkdir catalog-start
python catalog.py encrypt-catalog catalog-start my-catalog.age

# 3. Tell the tool where the catalog is (Linux, macOS, Termux)
export CATALOG_DIR="$PWD/my-catalog.age"
#    Windows PowerShell:  $env:CATALOG_DIR = "$PWD\my-catalog.age"

# 4. Add your first account (a dialog asks the questions; the passphrase is asked first)
python catalog.py new

# 5. Look around
python catalog.py find
python catalog.py show gmail-m3q9
python catalog.py validate
python catalog.py audit
```

Every command in the encrypted mode asks for the passphrase. To type it once and run many commands, use [`shell`](#shell--one-passphrase-many-commands).

On some systems the Python command is `python3` instead of `python`.

## Installation

| Component | Needed for | Link |
|---|---|---|
| Python 3.9 or newer | everything | [python.org](https://www.python.org/) |
| PyYAML | everything | [GitHub](https://github.com/yaml/pyyaml) |
| pyrage | the encrypted mode only | [GitHub](https://github.com/woodruffw/pyrage) |
| age (reference tool) | optional: recovery of a damaged file with `age -d` | [GitHub](https://github.com/FiloSottile/age) |
| Termux | Python on Android | [GitHub](https://github.com/termux/termux-app) · [F-Droid](https://f-droid.org/packages/com.termux/) |
| Syncthing | optional: your own way to copy files between devices | [syncthing.net](https://syncthing.net/) |
| Syncthing-Fork | optional: Syncthing on Android | [GitHub](https://github.com/Catfriend1/syncthing-android) · [F-Droid](https://f-droid.org/packages/com.github.catfriend1.syncthingandroid/) |
| Obsidian | optional: viewing the exported graph | [obsidian.md](https://obsidian.md/) |

```bash
git clone <repo>
cd catalog-scripts
pip install -r requirements.txt        # or: pip install PyYAML pyrage
```

- `pyrage` is imported in exactly one file (`catalogtool/protect/age_cipher.py`) and only when a command really encrypts or decrypts. The plain-folder mode and the whole test suite work without it.
- On Android, run the tool inside Termux. Installing `pyrage` in Termux was checked in practice (about 1.4 s per encryption or decryption of a small catalog on a phone).
- Moving files between devices is **outside** the tool. It works with one file and does not know how the copy got there.

## Configuration: where the catalog is

The path to the catalog is taken from the first of these that is set:

| Priority | Way | Example |
|---|---|---|
| 1 | the `--catalog` option | `--catalog /path/to/my-catalog.age` |
| 2 | the `CATALOG_DIR` environment variable | `export CATALOG_DIR=/path/to/my-catalog.age` |
| 3 | the `.env` file next to `catalog.py` | `CATALOG_DIR=/path/to/my-catalog.age` |

```bash
cp .env.example .env
# edit .env and write the full path; there are no substitutions, so do not use ~ or $HOME
```

- `.env` is **per device** (paths differ between Windows and Android). Do not synchronize it. It holds the path only: never a passphrase or a key.
- The path must already exist; the tool does not create it. Exceptions: `encrypt-catalog` creates its destination file, and `decrypt-catalog` needs an existing folder.
- `--catalog` is a common option of the commands. Run `python catalog.py --help` to see exactly where your version accepts it.

## Two modes

The **type of the path** chooses the mode. Nothing else has to be configured.

| | Plain-folder mode | Encrypted mode |
|---|---|---|
| The path is | a folder | a file |
| Storage | one YAML file per record | one file in the [age](https://github.com/FiloSottile/age) format (passphrase mode, scrypt) |
| Passphrase | none | asked at every run |
| Plaintext on disk | **yes** | **no** |
| Use it for | fictional test data | real data |

In the encrypted mode the tool checks, **before** asking for the passphrase, that the path is a regular file that begins with the line `age-encryption.org/v1`. Otherwise it prints "not an encrypted catalog", does not ask for the passphrase and exits with code 1. The file may have any name; the previous generation `catalog.age.prev` can be opened the same way.

In the plain-folder mode every run prints one warning line that the catalog is stored in plaintext.

## Commands at a glance

| Command | What it does | Changes the catalog? |
|---|---|---|
| [`new`](#new--create-a-record) | create a record (dialog or command line) | yes |
| [`show ID`](#show--print-a-record) | print a whole record | no |
| [`edit ID`](#edit--change-a-record) | change fields and methods of a record | yes |
| [`archive ID`](#archive--retire-a-record) | retire an account you no longer use | yes |
| [`delete ID`](#delete--remove-a-record) | remove a record of a deleted account | yes |
| [`find`](#find--search) | search records and methods | no |
| [`children ID`](#children--who-depends-on-this-account) | who depends on this account | no |
| [`validate`](#validate--check-the-format) | check the format and consistency | no |
| [`report NAME`](#reports-report) | seven read-only reports (counts, dates, vaults, phones, ...) | no |
| [`audit`](#audit-security-checks) | eight security checks, `OK` / `WARNING` / `ALERT` | no |
| [`export-graph`](#graph-for-obsidian-export-graph) | write the dependency map for Obsidian (plaintext!) | writes outside the catalog |
| [`encrypt-catalog`](#encrypt-catalog) | create an encrypted catalog | creates a file |
| [`decrypt-catalog`](#decrypt-catalog) | write the records as plain files (plaintext!) | writes outside the catalog |
| [`change-passphrase`](#change-passphrase) | set a new passphrase | yes |
| [`shell`](#shell--one-passphrase-many-commands) | one passphrase, many commands | as the commands do |

Common options: `--catalog PATH` and `--no-input` (never ask questions; every needed value must be on the command line). In the encrypted mode `--no-input` does **not** remove the passphrase request.

Exit codes of all commands: **0** success, **1** error or refusal, **2** invalid parameters. (`audit` also returns 1 when it finds an `ALERT`.)

## The sample catalog used in the examples

All outputs below come from this fictional catalog. Dates are calculated for 2026-12-05.

| ID | Criticality | Title | Sign-in methods | Recovery | Status |
|---|---|---|---|---|---|
| `gmail-m3q9` | useful | Personal Gmail | password (vault2, label `pw-main`, rotated 2025-01-01 every 365 days), totp (vault2) | recovery codes (vault2) | active |
| `bank-x7k2` | critical | Main bank | password (vault1, label `pw-main`), sso via `gmail-m3q9` | none | active |
| `forum-b7c3` | trivial | Hobby forum | sms (label `phone-main`), hardware key (label `yubikey-main`) | sms (label `phone-main`) | active |
| `forum-a1b2` | trivial | Old forum account | sms (label `phone-main`) | none | archived |

Record `bank-x7k2` is deliberately weak (it shares a password label with Gmail, depends on a less critical account, has no second factor and no recovery): it gives the `audit` something to report.

---

## Working with records

### `new` — create a record

Creates a record. Required: `--service`, `--title`, `--criticality`. Optional: `--kind`, any number of `--method` and `--recovery`.

**Interactive (the dialog asks everything):**

```bash
python catalog.py new
```

The dialog asks for service, title and criticality (numbered, no default), optionally the kind, then loops over sign-in methods (an empty Enter ends the loop), asks "Add recovery methods?" (default no), and shows a summary with "Create the record? [Y/n]". Fixed lists are chosen by **number** (see [Numbered menus](#numbered-menus)).

**Non-interactive:**

```bash
# password + TOTP + recovery codes, all in vault2
python catalog.py new --no-input \
  --service gmail --title "Personal Gmail" --kind email --criticality useful \
  --method "password:storage=vault2,label=pw-main,rotation_days=365,rotated=2025-01-01" \
  --method "totp:storage=vault2" \
  --recovery "recovery_codes:storage=vault2"
```

**Variations:**

```bash
# Sign in through another account (SSO) and recover through it; via is the ID of an existing record
python catalog.py new --no-input --service examplebank --title "Main bank" --criticality critical \
  --method "password:storage=vault1,label=pw-main" \
  --method "sso:via=gmail-m3q9" \
  --recovery "account_recovery:via=gmail-m3q9"

# Phone and hardware key as the second factor (a label names the physical object, never a number)
python catalog.py new --no-input --service forum --title "Hobby forum" --criticality trivial \
  --method "password:storage=vault3" \
  --method "sms:label=phone-main" \
  --method "hardware_key:label=yubikey-main"

# A passkey needs storage or label (at least one)
python catalog.py new --no-input --service example --title "Example" --criticality useful \
  --method "passkey:storage=vault2"

# Set factor and role yourself instead of using the defaults
python catalog.py new --no-input --service example --title "Example" --criticality useful \
  --method "password:storage=vault2,factor=first,role=main" \
  --method "sso:via=gmail-m3q9,factor=first,role=alternative"
```

**Method syntax:** `--method "type:key=value,key=value"`.

| Option | Allowed keys | Notes |
|---|---|---|
| `--method` | `storage`, `via`, `label`, `rotation_days`, `rotated`, `factor`, `role` | sign-in methods (`auth_methods`) |
| `--recovery` | `storage`, `via`, `label`, `rotation_days`, `rotated` | `factor` or `role` here is an error |

- Values contain no commas. Values on the command line are always **names**, never numbers (`storage=vault1`, not `storage=1`).
- The `note` key cannot be given on the command line. The type `other` requires a note, so it can only be added through the dialog.
- `rotated` is a date `YYYY-MM-DD`. In the dialog, typing `today` means today's date.

**Defaults** when `factor` or `role` are left out:

- `factor` comes from the [type table](#method-types) (for `other`: `first` if it is the first method of the record, otherwise `second`);
- `role` is `alternative` if an earlier method of the same record (in command-line order) has the same factor, otherwise `main`.

In the example above `sms` becomes `second/main` and `hardware_key` becomes `second/alternative`.

Missing `--service`, `--title` or `--criticality` with `--no-input` gives exit code 1. After a successful `new` the validation report is printed. The ID (`gmail-k7x2`) is generated automatically and never changes.

### `show` — print a record

Prints the whole record. Read-only: nothing is written.

```bash
python catalog.py show gmail-m3q9
```

```text
schema_version: 1
id: gmail-m3q9
title: Personal Gmail
service: gmail
kind: email
status: active
criticality: useful
created: "2024-03-01"
notes: ""
auth_methods:
  [0] password factor=first role=main storage=vault2 label=pw-main rotation_days=365 rotated=2025-01-01
  [1] totp factor=second role=main storage=vault2
recovery:
  [0] recovery_codes storage=vault2
```

- The number in brackets is the **zero-based** index of the method inside its own section. It is the same number you see in `validate` messages and use in `edit`.
- An empty section prints `(none)`. An archived record also shows its `archive` block (date and reason). Fields the schema does not know are printed too: nothing stored in the record is hidden.
- A missing or unreadable record gives exit code 1.

### `edit` — change a record

Changes a record. Everything is optional; with no option at all the **dialog** starts.

```bash
python catalog.py edit gmail-m3q9                       # dialog: pick an action by number
```

**Without a dialog:**

```bash
# Text fields
python catalog.py edit gmail-m3q9 --no-input --title "Gmail (personal)"
python catalog.py edit gmail-m3q9 --no-input --service gmail --kind email
python catalog.py edit gmail-m3q9 --no-input --criticality critical
python catalog.py edit gmail-m3q9 --no-input --notes "personal address"

# An empty string clears kind and notes
python catalog.py edit gmail-m3q9 --no-input --kind "" --notes ""

# Methods: add (appended at the end of the section)
python catalog.py edit gmail-m3q9 --no-input --add-method "sms:label=phone-main"
python catalog.py edit gmail-m3q9 --no-input --add-recovery "account_recovery:via=bank-x7k2"

# Methods: replace (index N, replaced as a whole) and remove
python catalog.py edit gmail-m3q9 --no-input --replace-method 1 "sms:label=phone-main"
python catalog.py edit gmail-m3q9 --no-input --remove-method 2
python catalog.py edit gmail-m3q9 --no-input --remove-recovery 0

# Several changes in one command
python catalog.py edit gmail-m3q9 --no-input \
  --replace-method 1 "sms:label=phone-main" \
  --remove-method 2 \
  --add-method "totp:storage=vault2"
```

| Option | Meaning |
|---|---|
| `--title`, `--service`, `--kind`, `--criticality`, `--notes` | change a field; an empty string clears `kind` and `notes`; an empty `--title` or `--service` and an invalid `--criticality` give exit code 2 |
| `--add-method SPEC`, `--add-recovery SPEC` | add a method (same syntax and limits as in [`new`](#new--create-a-record)) |
| `--replace-method N SPEC`, `--replace-recovery N SPEC` | replace the method with the index `N` **as a whole**; its old fields (including `note`) are not carried over |
| `--remove-method N`, `--remove-recovery N` | remove the method with the index `N` |

- Every `N` is the zero-based index **in the record before the edit**, so several replace and remove options in one command do not shift each other. Giving the same `N` twice, `N` in both a remove and a replace, or `N` out of range gives exit code 2.
- A method that is added or replaced without `factor` or `role` gets the same defaults as in `new`.
- Cannot be changed by any option: `schema_version`, `id`, `status`, `created`, `archive`. `status` changes only with `archive`. An archived record can be edited; its `archive` block stays.
- The order of application: replacements and removals first (by the original index), then the additions at the end of their section.

**What the command does:** builds the new record in memory, runs the error checks (including that every `via` exists), prints a **summary of the changes**, and asks "Apply? [Y/n]" (the default is yes; under `--no-input` there is no question, but the summary is printed anyway). On any error or on "no" nothing is written and the exit code is 1. Then the file is written atomically and the validation report is printed. Unknown fields of the record and of the methods you did not replace are preserved.

**The dialog** shows the record as `show` does and then the menu *Edit actions*:

```text
1 title   2 service   3 kind   4 criticality   5 notes
6 add sign-in method   7 replace sign-in method   8 remove sign-in method
9 add recovery method  10 replace recovery method  11 remove recovery method
```

An empty Enter finishes. For `kind` and `notes` the input `-` clears the field. Methods are picked by the index displayed in the list. Finishing without changes writes nothing and gives exit code 0. A method of the type `other` (which needs a note) can only be added in the dialog.

### `archive` — retire a record

For an account that is alive but no longer used. The record keeps its sign-in data but is marked as harmless.

```bash
python catalog.py archive forum-a1b2                                     # asks for the reason and the confirmation
python catalog.py archive forum-a1b2 --reason "no longer used"           # asks only the confirmation
python catalog.py archive forum-a1b2 --reason "no longer used" --neutralized   # no questions
```

- The confirmation question is: "Has the password been replaced with a placeholder and the record's secrets moved to vault3? [y/N]". The flag `--neutralized` answers "yes".
- The record gets `status: archived`, `criticality: trivial` and an `archive` block (date, reason). If the criticality was not `trivial`, the text `(previous criticality: X)` is appended to the reason.
- When confirmed: every `storage` becomes `vault3`, the `label` of password methods is removed, and `rotated` of the password method is set to today. Methods without `storage` (`hardware_key`, `sms`) are not touched.
- The file is renamed from `<id>.yaml` to `<id>.archived.yaml` (written first, then the old one is deleted). The ID does not change. Afterwards the validation report and the warnings `W04` to `W08` for the record are printed.
- Refused if the record does not exist, is already archived, or cannot be read.

### `delete` — remove a record

Only when the account itself has been deleted in the service.

```bash
python catalog.py delete forum-a1b2                              # type the ID again to confirm
python catalog.py delete forum-a1b2 --no-input --confirm forum-a1b2   # no questions
```

- **Refused** if the record does not exist, if the catalog contains unreadable files, or if any other record refers to it through `via` (the list of those records is printed: ID, status, section, method type).
- It prints the **shared labels**: every label of this record that another record also uses (label, other ID, section, method type), so you can see what else is affected.
- It reminds you to delete the secrets from the vaults by hand.
- Under `--no-input` the parameter `--confirm ID` is required and must equal the ID; without it the exit code is 1 and nothing is deleted.

---

## Searching and checking

### `find` — search

All filters are optional and combined with **AND**. Without filters it lists every record.

| Level | Filter | Meaning |
|---|---|---|
| record | `--status active\|archived` | status |
| record | `--criticality critical\|useful\|trivial` | criticality |
| record | `--kind STRING` | kind |
| record | `--service STRING` | service |
| record | `--text SUBSTRING` | case-insensitive search in id, title, service, kind and notes |
| method | `--method TYPE` | method type (`password`, `totp`, ...) |
| method | `--label LABEL` | label |
| method | `--via ID` | reference to another record |
| method | `--storage vault1\|vault2\|vault3` | vault |

```bash
python catalog.py find                                       # everything
python catalog.py find --status archived                     # only archived records
python catalog.py find --criticality critical                # all critical accounts
python catalog.py find --kind forum --status active          # filters combine
python catalog.py find --text gmail                          # text search
python catalog.py find --method totp                         # every TOTP method
python catalog.py find --label phone-main                    # everything that uses this phone
python catalog.py find --via gmail-m3q9                      # who is tied to this account
python catalog.py find --method password --storage vault1    # passwords kept in vault1
```

**Output.** Without method-level filters, one line per record:

```text
ID         | STATUS   | CRITICALITY | TITLE
bank-x7k2  | active   | critical    | Main bank
forum-a1b2 | archived | trivial     | Old forum account
forum-b7c3 | active   | trivial     | Hobby forum
gmail-m3q9 | active   | useful      | Personal Gmail
```

With at least one method-level filter, one line per **matching method** (the matched value is appended as an extra column):

```text
ID         | STATUS | CRITICALITY | TITLE          | SECTION      | TYPE | VIA
bank-x7k2  | active | critical    | Main bank      | auth_methods | sso  | gmail-m3q9
```

- The method-level filters search **both** sections (`auth_methods` and `recovery`), and all of them must be satisfied by the **same method**. A record whose label is on one method and whose storage is on another does not match.
- Sorted by ID, then by section (`auth_methods` first), then by position. An empty result prints a "nothing found" message and the exit code is 0.

### `children` — who depends on this account

Lists the records that refer to the given ID through `via`.

```bash
python catalog.py children gmail-m3q9
```

```text
ID        | TITLE     | STATUS | SECTION      | TYPE
bank-x7k2 | Main bank | active | auth_methods | sso
```

Use it before archiving or deleting an account, and to see how much hangs on one mailbox.

### `validate` — check the format

Checks the whole catalog for format and consistency errors.

```bash
python catalog.py validate              # exit code 1 if there are errors
python catalog.py validate --strict     # exit code 1 on warnings too (useful in scripts)
```

An error looks like this (the index is zero-based and counts inside its own section):

```text
[ERROR E11] gmail-m3q9: auth_methods[1].label: label must not be empty
```

Warnings are printed the same way with their `W` code, and the last line is a summary (records, errors, warnings). The meaning of every code is in [the message codes table](#message-codes). `validate` is also printed automatically after `new`, `edit`, `archive` and `delete`. It checks the **format**; for **security** views use [`audit`](#audit-security-checks).

---

## Reports (`report`)

`python catalog.py report NAME [options] [filters]` prints a **read-only** table. It never writes anything (no file is changed, no `.prev` is created, no plaintext reaches the disk in the encrypted mode). The output goes to the terminal only, and the terminal history is a known risk.

| Name | Answers the question |
|---|---|
| [`count`](#report-count) | how many records per service, kind, status, criticality, method type or vault |
| [`created`](#report-created) | which records were added before / after a date, oldest or newest first |
| [`auth-methods`](#report-auth-methods) | which sign-in methods does each record have |
| [`recovery`](#report-recovery) | which records have, or lack, a recovery method |
| [`vaults`](#report-vaults) | which secrets are kept in which vault |
| [`sms`](#report-sms) | which accounts use SMS, with which phone |
| [`phones`](#report-phones) | how many accounts hang on each phone |

**Every report accepts the filters of [`find`](#find--search)** (`--status`, `--criticality`, `--kind`, `--service`, `--text`, `--method`, `--label`, `--via`, `--storage`), combined with AND:

```bash
python catalog.py report count --by service --status active
python catalog.py report auth-methods --criticality critical
```

- A report includes every status unless you give `--status`.
- In the reports that list **methods** (`vaults`, `sms`, `phones`, `count --by method-type|storage`) the method filters select methods; in the other reports they select the records that have at least one matching method.
- Tables have a header line, columns separated by ` | `, no truncated values, `-` for an empty value, dates as `YYYY-MM-DD`. An empty result prints a "nothing found" message (exit code 0). Invalid parameters give exit code 2.
- Unreadable records are skipped, and the output then starts with `unreadable records skipped: N`.

### `report count`

Counts records (or methods) by a value, biggest first; equal counts are sorted by value.

```bash
python catalog.py report count --by service
python catalog.py report count --by kind
python catalog.py report count --by status
python catalog.py report count --by criticality
python catalog.py report count --by method-type          # all methods, both sections
python catalog.py report count --by storage              # methods that have a vault
python catalog.py report count --by service --status active --criticality useful
```

```text
VALUE       | COUNT
forum       | 2
examplebank | 1
gmail       | 1
total: 4
```

```text
VALUE          | COUNT
sms            | 3
password       | 2
hardware_key   | 1
recovery_codes | 1
sso            | 1
totp           | 1
total: 9
```

- A record without a `kind` is counted under `(no kind)`.
- For `--by service` and `--by kind` a note is printed above the table: values are counted **exactly as written**, so `Gmail` and `gmail` are two different services. Keep the spelling consistent; the tool does not normalize or look for duplicates.

### `report created`

Lists records by the date they were added to the catalog.

```bash
python catalog.py report created                                          # all, oldest first
python catalog.py report created --order newest-first
python catalog.py report created --created-before 2023-01-01              # strictly earlier than the date
python catalog.py report created --created-after 2023-01-01               # strictly later than the date
python catalog.py report created --created-after 2023-01-01 --created-before 2024-01-01 --order newest-first
```

```text
ID         | CRITICALITY | CREATED    | AGE_DAYS | TITLE
forum-a1b2 | trivial     | 2022-01-10 | 1790     | Old forum account
forum-b7c3 | trivial     | 2022-08-20 | 1568     | Hobby forum
bank-x7k2  | critical    | 2023-06-15 | 1269     | Main bank
gmail-m3q9 | useful      | 2024-03-01 | 1009     | Personal Gmail
```

- Both bounds are **strict** (`created < D`, `created > D`) and can be combined. `D` must be an ISO date, otherwise exit code 2.
- **`created` is the date of the record in the catalog, not the date the account was created at the service** (see [the meaning of `created`](#the-meaning-of-created)). `AGE_DAYS` is the age of the record.

### `report auth-methods`

Shows the **types** of the sign-in methods of each record, without their details, and how many there are.

```bash
python catalog.py report auth-methods                                     # most methods first
python catalog.py report auth-methods --order fewest-first                # weakest-looking first
python catalog.py report auth-methods --criticality critical
python catalog.py report auth-methods --criticality critical --order fewest-first
```

```text
ID         | CRITICALITY | COUNT | TYPES
bank-x7k2  | critical    | 2     | password,sso
forum-b7c3 | trivial     | 2     | sms,hardware_key
gmail-m3q9 | useful      | 2     | password,totp
forum-a1b2 | trivial     | 1     | sms
```

- `COUNT` is the number of methods; `TYPES` lists the type names exactly as stored, in file order, repeats repeated (`password,password,totp`). A record with no methods shows `(none)`.
- More methods does **not** mean safer: extra first-factor ways in are more ways for an attacker. Use [`audit`](#audit-security-checks) (`A02`) for the judgement.

### `report recovery`

Which records have, or lack, a recovery method. Give exactly one of `--has` or `--none`.

```bash
python catalog.py report recovery --has
python catalog.py report recovery --has --type recovery_codes       # only this recovery type
python catalog.py report recovery --none
python catalog.py report recovery --none --criticality critical     # critical accounts with no way back in
```

```text
ID         | CRITICALITY | TYPES
forum-b7c3 | trivial     | sms
gmail-m3q9 | useful      | recovery_codes
```

`--none` keeps records whose `recovery` is absent or empty (`TYPES` shows `(none)`). `--has` and `--none` together, neither of them, or `--type` with `--none` give exit code 2.

### `report vaults`

Lists the secrets by the vault that holds them, one row per method that has a `storage`.

```bash
python catalog.py report vaults                          # passwords (the default)
python catalog.py report vaults --method totp
python catalog.py report vaults --method recovery_codes
python catalog.py report vaults --method passkey --criticality critical
```

```text
ID         | CRITICALITY | VAULT  | TYPE     | LABEL   | ROTATED    | ROTATION_DAYS
bank-x7k2  | critical    | vault1 | password | pw-main | -          | -
gmail-m3q9 | useful      | vault2 | password | pw-main | 2025-01-01 | 365
```

Sorted by vault (`vault1`, `vault2`, `vault3`), then ID. `--method hardware_key` gives exit code 2: a hardware key has no `storage`.

### `report sms`

Every SMS method, in both sections, grouped by phone. The **label is the phone identifier**; the catalog stores no phone numbers.

```bash
python catalog.py report sms
python catalog.py report sms --label phone-main
python catalog.py report sms --status active --criticality critical
```

```text
LABEL      | ID         | CRITICALITY | SECTION      | FACTOR | ROLE
phone-main | forum-a1b2 | trivial     | auth_methods | second | alternative
phone-main | forum-b7c3 | trivial     | auth_methods | second | alternative
phone-main | forum-b7c3 | trivial     | recovery     | -      | -
```

`FACTOR` and `ROLE` are shown for sign-in methods only (a `*` after a value means it was not written in the file and the default was used, `?` means unknown). They are information only. `--method` is not accepted here.

### `report phones`

How many accounts depend on each phone: what is exposed if a SIM is lost or intercepted.

```bash
python catalog.py report phones
python catalog.py report phones --status active
```

```text
LABEL      | RECORDS | CRITICAL | USEFUL | TRIVIAL
phone-main | 2       | 0        | 0      | 2
```

`RECORDS` counts **distinct records** (a record with SMS in both sections counts once); the last three columns split them by criticality. Sorted by `RECORDS`, biggest first.

---

## Audit (security checks)

`python catalog.py audit [--details CODE ... | all] [--strict]` checks the records against a set of security rules. It is **not** `validate`: it does not check the format, and its codes (`A01` to `A08`) never mix with the `E` and `W` codes. It is read-only.

```bash
python catalog.py audit                       # the table of checks
python catalog.py audit --details A01         # what exactly is wrong in one check
python catalog.py audit --details A01 A02     # several checks
python catalog.py audit --details all         # everything
python catalog.py audit --strict              # exit code 1 on WARNING too (for scripts)
python catalog.py audit --strict && echo "clean"
```

```text
archived not checked: 1
unreadable records skipped: 0
CODE | CHECK                                        | STATUS  | FINDINGS
A03  | Criticality against storage                  | OK      | 0
A07  | Dependency cycles                            | OK      | 0
A08  | Too many dependents                          | OK      | 0
A01  | Critical record without recovery             | WARNING | 1
A06  | Overdue rotation                             | WARNING | 1
A02  | Critical record without a main second factor | ALERT   | 1
A04  | Criticality against the via parents          | ALERT   | 1
A05  | Password label shared between records        | ALERT   | 1
OK 3, WARNING 2, ALERT 3
```

`audit --details A04` prints, for example (the exact wording may differ):

```text
A04 Criticality against the via parents: ALERT
  [ALERT] bank-x7k2 (critical) -> gmail-m3q9 (useful): sso, auth_methods[1], one level lower
OK 3, WARNING 2, ALERT 3
```

- Statuses are sorted `OK`, then `WARNING`, then `ALERT`, so the worst news is at the **bottom**, where a long output does not push it out of the console. The same order is used inside `--details`.
- **Archived records are not checked** (the only exception is `A04`, see below). Unreadable records are skipped. Both numbers are always printed on the first two lines.
- Exit code: **0** when there is no `ALERT` (with `--strict`: no `WARNING` either), **1** otherwise, **2** for an unknown code in `--details`.

### The checks A01 to A08

| Code | Looks at | A finding means | What to do |
|---|---|---|---|
| **A01** | `critical` records with no `recovery` (absent or empty). `OK` / `WARNING` | no way back in if the main credential is lost | add a recovery method (a code set in a vault, a backup e-mail, SMS recovery); skip it if the identity provider takes care of it |
| **A02** | `critical` records and their second factor. `OK` / `WARNING` / `ALERT` | `ALERT`: no method with factor `second` and role `main`, so one stolen password opens the account. `WARNING`: some method has the role `alternative` | add a real second factor (TOTP, hardware key, code delivered to another account) with role `main` |
| **A03** | every method that has a `storage`, against the criticality. `OK` / `WARNING` / `ALERT` | `ALERT`: a more critical secret kept in a lower vault. `WARNING`: a less critical one kept in a stronger vault than it needs | move the secret to the matching vault (`critical` → `vault1`, `useful` → `vault2`, `trivial` → `vault3`) or fix the criticality |
| **A04** | each record against the records it depends on through `via` (both sections). `OK` / `WARNING` / `ALERT` | `ALERT`: the parent is **less** critical than the child, so compromising the parent compromises the child. `WARNING`: the parent is more critical | make the chain consistent, or remove the `via` |
| **A05** | `password` methods that share one `label` in several records. `OK` / `WARNING` / `ALERT` | one password opens several accounts. `ALERT` if any of them is `critical`, otherwise `WARNING` | give each account its own password label and its own password |
| **A06** | methods with `storage`, `rotation_days` and `rotated`. `OK` / `WARNING` | the secret is older than its own rotation period (due date = `rotated` + `rotation_days`, strictly before today) | change the secret and update `rotated` |
| **A07** | cycles in the `via` graph. `OK` / `WARNING` / `ALERT` | a group of accounts that trust each other with no root outside the group; the weakest member decides the strength of all. `ALERT` if any member is `critical` | break the cycle: move one `via` or remove it |
| **A08** | how many records depend on a record, directly or transitively. `OK` / `WARNING` | one anchor account (usually a mailbox) carries too many records: the limit is **10** for `critical` and **20** for `useful`, `trivial` has none | spread the dependencies over several accounts, or lower the criticality |

More about the rules:

- **A02** exempts a record whose first-factor methods are all `sso`: the second factor is then the provider's job. A `passkey` alone is **not** enough. **Many `WARNING` findings of A02 are expected by design**: every `alternative` method is reported, because every alternative way in is a way an attacker can use. It is a reminder, not an error.
- **A02** also lists, first and separately, methods whose `factor` or `role` is missing in the file (including `other` without `factor`), with the hint to add them with `edit`. A record with such methods gets at least a `WARNING`, never an `ALERT` from this alone.
- **A04** compares by the stored criticality. An archived parent is normally `trivial`, so an active record that depends on it is normally an `ALERT`. Archived children are not checked, and a `via` that points to a missing or unreadable record is skipped.
- **A05** ignores the labels of `sms` and `hardware_key` methods: a shared phone or key is expected (see [`report phones`](#report-phones)).
- **A06** does not report methods that have no rotation data.
- **A07** finds groups of accounts that reach each other: a ring of five is one finding, not ten chains.
- **A08** counts each dependent once, only active records. The limit is a constant (see [Settings](#settings)); the details show the breakdown `x critical, y useful, z trivial`.

---

## Graph for Obsidian (`export-graph`)

Writes the dependency map as Markdown files that [Obsidian](https://obsidian.md/) shows as a graph: every account is a node, an arrow goes from an account to the accounts that depend on it, and the criticality is a tag. You can see at a glance how evenly the dependencies are spread (a mailbox with ten accounts hanging on it, another with three) and where a `trivial` account is tied to a `critical` one.

> ⚠️ **`export-graph` writes plaintext.** The files are a map of all your accounts: the IDs (they contain the service slug), the criticality tags and the dependencies. They hold no titles, notes, storages, labels, phones or secrets, but they still show the whole structure of your accounts to anybody who reads them. Do **not** put the export into a synchronized folder (Syncthing, cloud storage, a shared directory) unless that is exactly what you want. On Android the code does not forbid it, but the storage may be unencrypted, so do not export a real catalog there; it was not tested on Android.

```bash
mkdir -p ~/vault
python catalog.py export-graph ~/vault               # creates ~/vault/Obsidian_chart
python catalog.py export-graph --clean ~/vault       # removes ~/vault/Obsidian_chart
```

**What happens:**

1. `DST_DIR` (here `~/vault`) must exist; its content is not checked. The tool creates the folder `DST_DIR/Obsidian_chart` in it. If that folder already exists the command refuses and points to `--clean`. These checks come **before** the passphrase request.
2. In the encrypted mode it asks for the passphrase. A warning is printed.
3. You type the word `export`. This is always interactive: `--no-input` does not bypass it, and without a terminal the exit code is 1. Anything else aborts and nothing is created.
4. It creates the folder, the empty marker file `.catalog-graph`, and one file `<id>.md` per record.

```text
Type 'export' to confirm: export
Exported 4 files to: /home/user/vault/Obsidian_chart
```

**The files.** Each file holds only a tag line and, for a parent, the links to its children.

`gmail-m3q9.md` (a parent: `bank-x7k2` depends on it):

```text
#useful

- [[bank-x7k2]]
```

`bank-x7k2.md`, `forum-b7c3.md` and `forum-a1b2.md` (no children, so only the tag line):

```text
#critical
```

```text
#trivial
```

```text
#trivial #archived
```

- Tags are `#critical`, `#useful`, `#trivial`, plus `#archived` for archived records and `#unreadable` for a file that cannot be read. Every `via` of both sections (sign-in and recovery) becomes one arrow from the parent to the child; two links between the same pair are written once.
- Accounts that depend on nothing and on which nothing depends appear as unlinked nodes.

**Viewing it.** In Obsidian choose *Open folder as vault* and pick `Obsidian_chart`, open the **Graph view** and switch on **Tags** and **Arrows** in its settings. The arrows then run from the parent to its children and the tags become hub nodes. The tool does not create the `.obsidian` folder; if you want colored groups by tag, configure them in Obsidian yourself.

**Removing it (`--clean`).** Removes only `DST_DIR/Obsidian_chart` and only if it contains the marker `.catalog-graph` (otherwise it refuses: "not an export folder, delete it manually"). It prints `N md files, M other files`, asks `Delete? [y/N]` (under `--no-input` the flag `--yes` is required), overwrites every file with random bytes, renames it to a random name and deletes it; symbolic links are deleted without being followed. An error on one file does not stop the rest: the failures are listed and the exit code is 1. It opens no catalog and asks for no passphrase.

> ⚠️ **The overwriting is best-effort.** It is not guaranteed to erase the content on SSD and flash storage or on journaling and copy-on-write file systems: the old blocks may stay on the medium. The traces that Obsidian keeps in its own cache outside the vault folder and the traces of synchronization tools are **not touched at all**. Removing the export folder does not guarantee that the map of your accounts is gone.

---

## Encrypted catalog commands

### `encrypt-catalog`

```bash
python catalog.py encrypt-catalog SRC_DIR DST_FILE
```

Creates the encrypted catalog `DST_FILE` from a plain-folder catalog `SRC_DIR`. `--catalog` is ignored (the command takes its own paths).

```bash
# A brand-new empty catalog (there is no `init` command: an empty folder is the starting point)
mkdir catalog-start
python catalog.py encrypt-catalog catalog-start my-catalog.age

# Turn an existing plain-folder catalog into an encrypted one
python catalog.py encrypt-catalog ~/old-catalog ~/my-catalog.age
```

1. The source folder is validated first; errors stop the command, warnings are shown. Unreadable files count as errors.
2. `DST_FILE` must not exist yet. The new passphrase is asked twice.
3. Only the record files go into the encrypted file. The file is written and then **verified**: every file is decrypted and compared with the folder.
4. In the normal mode the tool offers to **delete the source record files**: type `delete` (lower case) to confirm, anything else keeps them. Only the included record files are removed; the folder is removed only if it is empty afterwards. Under `--no-input` nothing is offered or deleted.
5. A reminder is printed: deleting does not erase data on SSD and flash storage, and copies elsewhere remain.

### `decrypt-catalog`

> ⚠️ Writes every record as plaintext. Not with real data on Android.

```bash
python catalog.py decrypt-catalog my-catalog.age ~/plain-out
```

`DST_DIR` must exist and be **empty**. The tool asks for the passphrase, prints a warning, and you type `decrypt`. This is always interactive (`--no-input` does not bypass it; without a terminal the exit code is 1). The source file is not changed.

Inside [`shell`](#shell--one-passphrase-many-commands) the command has another form: `decrypt-catalog DST_DIR` creates the folder `DST_DIR/Catalog_decrypted` and writes the records into it.

### `change-passphrase`

```bash
python catalog.py change-passphrase
```

Opens the catalog with the current passphrase, asks for the new one (twice) and rewrites the file. The previous generation `<name>.prev` is **kept** and still opens with the **old** passphrase; a later save in a new session replaces it. If the old passphrase was compromised, `<name>.prev` and every other old copy of the file stay readable with it: delete them yourself.

### `shell` — one passphrase, many commands

```bash
python catalog.py shell
```

The catalog is opened once (one passphrase), and you type commands in the same syntax as on the command line, without `python catalog.py` and without `--catalog`:

```text
find --criticality critical
report phones
audit --details A02
show bank-x7k2
exit
```

- Exit with `exit`, `quit` or Ctrl+D. In the plain-folder mode it works without a passphrase.
- It accepts every command above except `encrypt-catalog` and `shell`.
- **Timeout: 7 minutes of inactivity.** The timer is held while a command runs. On expiry the catalog and the passphrase are dropped from memory, and the next command asks for the passphrase again.
- **`export-graph` and `decrypt-catalog` ask for the passphrase again** (compared with the one in memory; nothing is decrypted again), and do not ask for the words `export` / `decrypt`. A wrong passphrase refuses that command only; the session goes on. `export-graph --clean` needs no passphrase.
- After a failed write the in-memory state is discarded and reloaded from the disk.

### The passphrase

The passphrase is the **only** secret. The file can be attacked offline, so its strength is the strength of the passphrase.

- It is asked only interactively (`getpass`, no echo), at every run and at the start of a session. It is never taken from arguments, the environment, a file or standard input. Without a terminal the exit code is 1.
- When created or changed it is entered twice. **Hard minimum: 20 characters.** Warnings (no refusal): fewer than 6 words (separators: space and hyphen), non-ASCII characters (ASCII is recommended so that the phrase does not depend on keyboard layouts), leading or trailing whitespace. It is not normalized and not trimmed.
- A wrong passphrase and a damaged file are not distinguished: "wrong passphrase or damaged file", exit code 1.
- **It cannot be recovered.** Keep a spare copy **offline only** (for example on paper), never in digital form together with the catalog.

---

## Everyday recipes

| I want to... | Run |
|---|---|
| add an account | `new` |
| see what is wrong with my accounts, worst first | `audit`, then `audit --details all` |
| find critical accounts with no second factor | `audit --details A02` |
| find critical accounts with no way back in | `report recovery --none --criticality critical` |
| see everything that depends on one mailbox | `children gmail-m3q9`, and `audit --details A08` |
| see what breaks if I lose my phone | `report phones`, then `report sms --label phone-main` |
| find reused passwords | `audit --details A05` |
| find secrets that are overdue for rotation | `audit --details A06` |
| see where my TOTP secrets live | `report vaults --method totp` |
| see how many accounts per service | `report count --by service` |
| find the oldest records | `report created --order oldest-first` |
| stop using an account | `children ID` (who depends on it), then `archive ID` |
| the account was deleted at the service | `delete ID` |
| move test data into an encrypted catalog | `encrypt-catalog ~/test-catalog ~/my-catalog.age` |
| change the passphrase | `change-passphrase` (then deal with `<name>.prev`) |
| look at the dependency map | `export-graph ~/vault`, open it in Obsidian, then `export-graph --clean ~/vault` |
| run many commands with one passphrase | `shell` |

---

## Reference: the record

### Files and IDs

One record = one YAML file. The catalog is **flat**, there are no subfolders.

```text
catalog/                       (plain-folder mode)
  gmail-m3q9.yaml              an active record
  forum-a1b2.archived.yaml     an archived record
  .stignore                    created by you; contains: *.tmp

my-catalog.age                 (encrypted mode: the working file)
my-catalog.age.prev            (the state at the start of the session)
```

- File names: `<id>.yaml` (active), `<id>.archived.yaml` (archived). Files and folders that start with a dot (`.stfolder`, `.stversions`) and `*.tmp` files are ignored.
- The ID has the form `<slug>-<4 random characters>`, for example `gmail-k7x2`. The slug comes from `service` (lower case, everything outside `a-z0-9` becomes `-`, repeats collapsed, edges trimmed; an empty slug becomes `acc`). The suffix uses the alphabet `abcdefghjkmnpqrstuvwxyz23456789` (no `i`, `l`, `o`, `0`, `1`). On creation the tool checks that the ID is unused and regenerates the suffix on a collision.
- **The ID never changes.** Archiving changes only the file name.

### The record format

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

notes: ""
```

The key order when the tool writes a file is fixed. Top level: `schema_version`, `id`, `title`, `service`, `kind`, `status`, `criticality`, `created`, `auth_methods`, `recovery`, `archive`, `notes`. Inside a method: `type`, `factor`, `role`, `storage`, `via`, `label`, `note`, `rotation_days`, `rotated`. An empty section is written as `recovery: []`.

| Field | Meaning |
|---|---|
| `schema_version` | always `1` |
| `id` | the immutable identifier |
| `title` | a human-readable title |
| `service` | the service name (the ID slug comes from it) |
| `kind` | the type of the service (`bank`, `email`, `social`, ...), optional |
| `status` | `active` or `archived` |
| `criticality` | `critical` → `vault1`, `useful` → `vault2`, `trivial` → `vault3` |
| `created` | the date of the record in the catalog (see below) |
| `auth_methods` | everything that takes part in signing in, including the second factor |
| `recovery` | everything that does not take part in signing in (backup mailbox, recovery codes, SMS recovery) |
| `archive` | only for archived records: `date` and `reason` |
| `notes` | free text; **never put a secret here** |

### The meaning of `created`

`created` is the date the record was **written into the catalog**. It is **not** the date the account was created at the service, and it says nothing about the real age of the account. It is not editable and never backdated: no command changes it. So the `AGE_DAYS` of `report created` is the age of the record, and a rotation that looks overdue may simply be a record that was added late.

### Method fields

| Field | Meaning | Allowed in |
|---|---|---|
| `type` | the method type (required) | both sections |
| `factor` | `first` or `second` | `auth_methods` only |
| `role` | `main` or `alternative` | `auth_methods` only |
| `storage` | `vault1`, `vault2` or `vault3`: where the secret is kept | both sections; forbidden for `hardware_key` |
| `via` | the ID of another record (never the record's own ID) | both sections |
| `label` | a non-empty string | both sections |
| `note` | free text | both sections |
| `rotation_days` | a positive integer | only methods that have `storage` |
| `rotated` | an ISO date `YYYY-MM-DD` | only methods that have `storage` |

Free text is allowed only in `notes` (record) and `note` (method). Fields the tool does not know give a warning (`W01`); the removed fields `description`, `ext` and `required` are never written any more, and disappear from a file that the tool rewrites.

### Method types

**Sign-in methods (`auth_methods`)**

| Type | Required | Default factor |
|---|---|---|
| `password` | `storage` | first |
| `sso` | `via` | first |
| `passkey` | `storage` or `label` (at least one) | first |
| `totp` | `storage` | second |
| `sms` | `label` (the phone) | second |
| `code_delivery` | `via` | second |
| `hardware_key` | `label`; `storage` is forbidden | second |
| `other` | `note` | undefined |

**Recovery methods (`recovery`)**

| Type | Required |
|---|---|
| `account_recovery` | `via` |
| `sms` | `label` (the phone) |
| `recovery_codes` | `storage` |
| `other` | `note` |

### `factor` and `role`

- `factor` says which authentication step the method belongs to: **`first`** is the primary credential (password, SSO, passkey), **`second`** is an additional confirmation (TOTP, an SMS code, a code delivered to another account, a hardware key).
- `role` says whether the method is the usual way (**`main`**) or one of several interchangeable ways to pass the same factor (**`alternative`**). An alternative can replace the main method of the same factor.

| Method | factor / role |
|---|---|
| password | first / main |
| SSO on the same record | first / alternative |
| TOTP | second / main |
| SMS as a fallback | second / alternative |

If a hand-edited record has no `factor` or `role`, the tool uses the defaults (`role` is `main`; `factor` comes from the type table; for `other` it stays undefined) and marks such values with `*` (or `?` when unknown) in the reports.

### Labels

A **label** is an opaque name of a shared physical object or a shared secret, for example `pw-a`, `phone-main`, `yubikey-main`.

- Labels are compared **by value only** (exact, case-sensitive), regardless of the method type and the section. The section and the type are always shown in the output.
- You assign them. Using one label for two different objects produces a false match.
- A label is **never** a real number or a secret. A phone number, a TOTP seed or a password belongs in a vault, not in the catalog.

### References (`via`)

`via` holds the ID of another record: the account this one depends on (SSO through it, recovery through it, a code delivered to it). The dependency graph is computed from these references. A `via` must point to an existing record and never to the record itself.

### Numbered menus

In dialogs, fixed lists are chosen **by number**. The numbering is fixed and never renumbered. On the command line you always use **names**, never numbers.

| List | Numbers |
|---|---|
| sign-in method types | 1 password, 2 sso, 3 passkey, 4 totp, 5 sms, 6 code_delivery, 7 hardware_key, 8 other |
| recovery types | 1 account_recovery, 2 sms, 3 recovery_codes, 4 other |
| vaults | 1 vault1, 2 vault2, 3 vault3 |
| criticality | 1 critical, 2 useful, 3 trivial |
| factor | 1 first, 2 second |
| role | 1 main, 2 alternative |
| edit actions | 1 title, 2 service, 3 kind, 4 criticality, 5 notes, 6 add sign-in method, 7 replace sign-in method, 8 remove sign-in method, 9 add recovery method, 10 replace recovery method, 11 remove recovery method |

Each menu prints its list and accepts only the digits from it. A default is shown in brackets and accepted with an empty Enter. An empty Enter in the type menu of a method loop ends the loop. The criticality has no default.

### Method indexes are zero-based

The methods of a section are numbered from **zero**, and the same number means the same thing everywhere: in `validate` messages, in the output of `show`, in the options of `edit` and in the lists of the edit dialog. The `recovery` section is numbered from zero again, independently. (This is a deliberate exception to the one-based menus above.)

### Message codes

**Errors** (`validate` exits with 1)

| Code | Condition |
|---|---|
| E01 | file unreadable: not UTF-8, not YAML, duplicate keys, root is not a mapping |
| E02 | `schema_version` missing or not 1 |
| E03 | required field missing or of the wrong type |
| E04 | `id` has a wrong format or does not match the file name |
| E05 | two files with the same `id` |
| E06 | `status` invalid or does not match the file name suffix |
| E07 | `criticality` invalid |
| E08 | a date is not in ISO format (`created`, `rotated`, `archive.date`) |
| E09 | unknown method `type` for the section |
| E10 | a binding required by the type is missing (for example `label` for `sms`) |
| E11 | an invalid value: `storage`, `via` format, empty `label` |
| E12 | `via` points to a missing record or to the record itself |
| E13 | the `archive` block is missing or incomplete for an archived record, or present for an active one |
| E14 | wrong types or values of optional fields; `factor` or `role` in `recovery`; rotation fields on a method without `storage`; `storage` on `hardware_key` |

**Warnings**

| Code | Condition |
|---|---|
| W01 | unknown field (top level or inside a method) |
| W02 | empty `auth_methods` |
| W03 | an extra file in the catalog folder (including `*.sync-conflict-*`) |
| W04 | archived record whose `criticality` is not `trivial` |
| W05 | archived record with a `storage` that is not `vault3` |
| W06 | archived record with a `label` on a password method |
| W07 | archived record: the password has no `rotated`, or it is earlier than the archive date |
| W08 | an archived record is referenced through `via` by an **active** record |

---

## Security notes

- **The catalog holds no secrets**, so a leak reveals the map of your accounts, not access to them. Do not put secrets into `notes` or `note` either.
- **In the model:** malware that reads files on disk, a leaked or lost copy of the file, a lost device, network attacks (the tool makes **no** network connections).
- **Out of the model:** malware that is active while the passphrase is typed or while the catalog is in memory (a keylogger, reading the process memory); the swap file and hibernation; a targeted intrusion. Python does not overwrite memory on exit: the references are dropped, the bytes are not wiped. This is an accepted risk.
- **No assumption is made about the protection of the device.** The protection of the catalog does not depend on storage encryption or the screen lock. That is why the plain-folder mode, `decrypt-catalog` and `export-graph` must not be used with real data on Android.
- **Console and history.** The output of commands reaches the terminal history. Values you give as options (for example `--title` or `--notes`) reach the shell history, so prefer the dialog for anything sensitive. Encrypt the swap file and hibernation with the means of the operating system. On Android a keyboard without cloud features is preferable for the passphrase.
- **No logs** are written and **no temporary files** are created outside the catalog's directory.

### Copies, synchronization and what to do when something goes wrong

The tool makes no backups and moves no files. Keep at least one copy of the encrypted file **off the main device**, and the passphrase **offline**. The encrypted file may lie anywhere, including cloud storage, as long as the passphrase is strong. If a tool such as [Syncthing](https://syncthing.net/) watches the folder, exclude temporary files in `.stignore`:

```text
*.tmp
```

The tool does not look for conflicting copies and does not detect that a file was replaced by an **older valid** version; any copy can be opened with `--catalog`. A substituted file without the passphrase gives an open error.

| Situation | What happens and what to do |
|---|---|
| Lost device | The file is encrypted, and the passphrase protects it. If the passphrase may be compromised, run `change-passphrase` elsewhere; copies of the old file on other devices stay readable with the old passphrase |
| Compromised device (malware) | Reading the file from the disk gives nothing. Intercepting the passphrase or reading the memory is out of the model |
| Lost passphrase | It cannot be recovered; this is deliberate. Only the offline copy helps |
| Damaged file | Use `<name>.prev` (after a passphrase change it opens with the **old** passphrase) or your own copy. The reference tool [age](https://github.com/FiloSottile/age) can decrypt the file too (`age -d`) |
| A mistake while editing | `<name>.prev` holds the state at the start of the session; replace the working file with it by hand. Do it **right away**: a save in a new session overwrites `<name>.prev` |
| The old passphrase was compromised after a change | `<name>.prev` and all copies of the old file open with it; delete `<name>.prev` by hand if needed |

## Settings

All tunable constants live in `catalogtool/settings.py`. They are plain constants: not read from `.env`, the environment or the command line. If a value is ever made configurable, only this file changes.

| Constant | Value | Meaning |
|---|---|---|
| `SESSION_TIMEOUT_SECONDS` | 420 | 7 minutes of inactivity in `shell` |
| `PASSPHRASE_MIN_LENGTH` | 20 | the hard minimum of the passphrase |
| `PASSPHRASE_WARN_WORDS` | 6 | warning for fewer words |
| `A08_MAX_DEPENDENTS` | critical 10, useful 20, trivial no limit | limits of the audit check A08 |
| `EXPORT_DIR_NAME` | `Obsidian_chart` | the folder created by `export-graph` |
| `EXPORT_MARKER_NAME` | `.catalog-graph` | the marker that allows `--clean` |
| `DECRYPT_DIR_NAME` | `Catalog_decrypted` | the folder made by `decrypt-catalog` inside `shell` |

## Development

```bash
cd catalog-scripts
python -m unittest discover          # run all tests
python -m compileall .               # syntax check
```

- Dependencies: the standard library and PyYAML (with `yaml.SafeLoader`, without libyaml); `pyrage` only for the encrypted mode, imported in exactly one file (`catalogtool/protect/age_cipher.py`).
- Tests run in temporary directories, with fictional data, without the network. The specification is `SPEC.md`.

### Verification on your devices

Some points depend on the device. Run these on every device where the catalog is used:

```bash
# 1. the version of pyrage
pip show pyrage

# 2. the passphrase must not be visible while typed (important in Termux)
python -c "import getpass; print('OK', len(getpass.getpass('Passphrase: ')))"

# 3. fsync must not raise (important in the Android shared storage)
python -c "import os; f=open('catalog.age','ab'); f.write(b''); f.flush(); os.fsync(f.fileno()); print('fsync OK')"

# 4. a catalog file opens with the reference age tool (age asks the passphrase itself)
age -d -p my-catalog.age > decrypted.json
head -c 120 decrypted.json; echo
```

The `age` binary is **not** needed by the tool: it is only a recovery tool for a damaged file. Delete `decrypted.json` afterwards (it is plaintext).

## License

GNU General Public License version 3 (GPL v3). See the `LICENSE` file for the full text.
