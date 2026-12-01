Account Catalog — Stage 3 (revision 5)

A CLI utility for managing an account catalog. Stores account metadata, including authentication methods, recovery methods, criticality, and status.

The catalog is stored in one of two modes: a folder with plain YAML files (the plain-folder mode, for test data) or one encrypted file (the encrypted mode, the real data). The type of the path chooses the mode.

⚠️ Important: The plain-folder mode, `decrypt-catalog` and `export-graph` write plaintext to the disk. With real data use the encrypted mode only, and never on Android, where the storage of the application may not be encrypted. `export-graph` additionally writes a map of all your accounts — see "Exporting the Graph for Obsidian".

Installation

bash
# Clone the repository
git clone <repo>
cd catalog-scripts

# Install dependencies
pip install -r requirements.txt
# or
pip install PyYAML pyrage


`pyrage` is needed only for the encrypted mode. It is imported in exactly one file (`catalogtool/protect/age_cipher.py`) and only when a command really encrypts or decrypts. The plain-folder mode and the whole test suite work without it.

Configuration

The data catalog path can be specified using one of the following methods (in order of precedence):

Command-line argument: --catalog /path/to/catalog
Environment variable: CATALOG_DIR
.env file located next to catalog.py:
CATALOG_DIR=/path/to/catalog


The .env file is device-specific (paths differ between Windows and Android). Exclude it from synchronization. It stores the path only; no passphrase and no key may ever be written there.

Example .env setup:

bash
cp .env.example .env
# Edit CATALOG_DIR


The path must already exist — the utility does not create it. The only exceptions are `encrypt-catalog`, which creates its destination file, and `decrypt-catalog`, which needs an existing empty folder.

The Two Modes

The type of the path chooses the mode. Nothing else has to be configured.

Plain-folder mode (the path is a folder)

The records are stored as plain YAML files, one file per record. Every run prints one warning line that the catalog is stored in plaintext. Use this mode with fictional test data only, and not on Android.

Encrypted mode (the path is a file)

The whole catalog is stored in one file in the [age](https://github.com/FiloSottile/age) format (passphrase mode, scrypt). The decrypted catalog exists only in the memory of the running process; there are no temporary files with plaintext.

The tool checks before asking the passphrase that the path exists, that it is a regular file, and that its content begins with the line `age-encryption.org/v1`. Otherwise the error "not an encrypted catalog" is printed, the passphrase is not requested, and the exit code is 1. The file may have any name; `catalog.age.prev` can be opened the same way.

Data Directory Structure

Plain-folder mode:

catalog/
  gmail-m3q9.yaml           # active entry
  bank-x7k2.yaml
  forum-a1b2.archived.yaml  # archived entry
  .stignore                 # user-created, contains: *.tmp


Encrypted mode:

catalog.age          # the working file
catalog.age.prev     # the state at the start of the session


Files and directories starting with a dot (such as .stfolder and .stversions), as well as *.tmp files, are ignored.

File Naming

One entry = one YAML file. The catalog is flat, there are no subfolders.

Active entry: <id>.yaml
Archived entry: <id>.archived.yaml

The <id> is never changed. Archiving changes only the file name, not the ID.

The ID format is <slug>-<4 random characters>, for example gmail-k7x2:

the slug is derived from service: lowercase, everything outside [a-z0-9] replaced by -, repeated dashes collapsed, edges trimmed; an empty slug becomes acc;
the suffix is 4 characters from the alphabet abcdefghjkmnpqrstuvwxyz23456789 (no i, l, o, 0, 1), generated with secrets.

On creation the tool checks that the same ID is not used by any file (active or archived) and regenerates the suffix on a collision.

Entry Format (YAML)

yaml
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

The key order when the tool writes a file is fixed:

top level: schema_version, id, title, service, kind, status, criticality, created, auth_methods, recovery, archive, notes;
inside a method: type, factor, role, storage, via, label, note, rotation_days, rotated.

recovery: [] is written when the section is empty.

Entry Fields
Field	Description
schema_version	Always 1
id	Immutable identifier: <slug>-<4 random characters>
title	Entry title
service	Service name (used to generate the slug)
kind	Service type (bank, email, social, ...)
status	active or archived
criticality	critical → vault1, useful → vault2, trivial → vault3
created	Date of the record in the catalog (YYYY-MM-DD), not the date of the account itself
auth_methods	Authentication methods (password, TOTP, SMS, SSO, passkey, ...)
recovery	Recovery methods (backup email, recovery codes, SMS recovery, ...)
archive	Archiving metadata (only for archived entries: date, reason)
notes	Free-form text

The Meaning of `created`

`created` is the date of the record in the catalog: the day the entry was written into the catalog. It is not the date when the account itself was created at the service, and it says nothing about the age of the account.

The field is not editable and it is never backdated: no command of the tool changes it (`edit` cannot change `schema_version`, `id`, `status`, `created` or `archive`). The `report created` report and the check A06 use it as the date of the record.

Because it is the date of the record, the age that `report created` shows (`AGE_DAYS`) is the age of the entry in the catalog, and a rotation that looks overdue may simply be a record that was added to the catalog late.

Removed fields

The fields description (top level), ext (top level) and required (inside a method) were removed in revision 2. They are no longer part of the schema:

they are now unknown fields and produce the warning W01 (not an error);
the tool never writes them any more;
there is no --description option for new any more.

The removal is deliberate: the catalog should hold as little extra detail as possible. Free text is only allowed in notes (entry level) and note (method level).

The edit command preserves the unknown fields of the entry and of the methods that it does not replace. The fields that were removed above are never written by the tool, so they disappear from a file that the tool rewrites; every other unknown field stays unchanged.

Method Fields
Field	Meaning	Allowed in
type	Method type (required)	both sections
factor	first or second	auth_methods only
role	main or alternative	auth_methods only
storage	vault1, vault2 or vault3	both sections; forbidden for hardware_key
via	ID of an existing record, not the record's own ID	both sections
label	Non-empty string	both sections
note	Free-form text	both sections
rotation_days	Positive integer	only methods that have storage
rotated	ISO date (YYYY-MM-DD)	only methods that have storage

factor and role

factor says which authentication step the method belongs to:

first — the primary credential (password, SSO, passkey);
second — an additional confirmation (TOTP, SMS code, code delivered to another account, hardware key).

role says whether the method is the usual way (main) or one of several interchangeable ways to pass the same factor (alternative).

A method that is needed at every sign-in is main. An alternative can replace a main of the same factor. The example from the specification:

password	first / main
SSO on the same entry	first / alternative
TOTP	second / main
SMS as a fallback	second / alternative

Stage 1 only validates and stores these fields. Their analytical meaning (single points of failure, alternatives) is a stage 3 topic.

Defaults when the fields are absent in a file (e.g. hand-edited entries): role is main; factor is taken from the type table below (for other it stays undefined, no error). The new command always writes both fields explicitly.

Authentication Method Types (auth_methods)
Type	Required Field	Default Factor
password	storage	first
sso	via	first
passkey	storage or label (at least one)	first
totp	storage	second
sms	label (phone)	second
code_delivery	via	second
hardware_key	label; storage is forbidden	second
other	note	undefined in files

Recovery Method Types (recovery)
Type	Required Field
account_recovery	via
sms	label (phone)
recovery_codes	storage
other	note

Labels (label)

A label is an opaque identifier of a shared physical object or a shared secret, for example pw-a, phone-main, yubikey-main.

Labels are compared by value only. Two methods share a label when their label strings are equal (exact, case-sensitive), regardless of the method type and regardless of the section. The section and the type are always shown in the output.

Labels are assigned by the user. Reusing one label for two different objects produces a false match.

A label must never be a real number or a secret: it is only a name. The value of a phone number, a TOTP secret or a password belongs in a vault, not in the catalog.

References (via)

A reference to another entry's ID. The graph is computed by reverse traversal.

Numbered Menus

Fixed lists are chosen by number in the dialogs. The numbering tables are fixed and are never renumbered:

List	Numbers
auth_methods types	1 password, 2 sso, 3 passkey, 4 totp, 5 sms, 6 code_delivery, 7 hardware_key, 8 other
recovery types	1 account_recovery, 2 sms, 3 recovery_codes, 4 other
Vaults	1 vault1, 2 vault2, 3 vault3
Criticality	1 critical, 2 useful, 3 trivial
Factor	1 first, 2 second
Role	1 main, 2 alternative
Edit actions (edit dialog)	1 title, 2 service, 3 kind, 4 criticality, 5 notes, 6 add sign-in method, 7 replace sign-in method, 8 remove sign-in method, 9 add recovery method, 10 replace recovery method, 11 remove recovery method

Dialog rules:

each menu prints its numbered list; only the digits from the list are accepted, anything else is rejected with a message and asked again;
a default value, if any, is shown in brackets and is accepted by an empty Enter;
an empty Enter in the type menu of a method loop ends that loop;
criticality has no default, so an empty Enter is not accepted there.

Command-line parameters always use explicit names, never numbers: --method "password:storage=vault1", --criticality critical, and so on.

Method Indexes (zero-based)

The methods of a section are numbered from zero. The same number means the same thing everywhere: in the messages of validate, in the output of show, in the options of edit and in the lists of the edit dialog.

Example — a record whose second sign-in method has an empty label produces this message:

[ERROR E11] gmail-m3q9: auth_methods[1].label: label must not be empty

The same record shown by show prints the methods with the same indexes:

auth_methods:
  [0] password factor=first role=main storage=vault1
  [1] sms factor=second role=main label=

The error is in the method shown as [1], and the index counts within its own section: the recovery section is numbered from zero again, independently.

The indexes of the edit options (--replace-method, --remove-method, ...) are zero-based as well, and they always refer to the record before the edit: several replace and remove options in one command do not shift each other.

This zero-based numbering of the method lists is a deliberate exception to the one-based fixed-list menus above: one number means the same thing everywhere.

Commands

catalog validate [--strict]

Validates the entire catalog.

Exit codes:

0 — success
1 — errors found (or warnings when --strict is enabled)
2 — invalid arguments
catalog find [filters]

Filters are combined using AND logic:

Record-level filters:
--status active|archived
--criticality critical|useful|trivial
--kind STRING
--service STRING
--text SUBSTRING (searches id, title, service, kind and notes, case-insensitively)

Method-level filters:
--method TYPE (password, totp, ...)
--label LABEL
--via ID
--storage vault1|vault2|vault3

The method-level filters search both sections (auth_methods and recovery) and must all be satisfied by the same method. A record whose label is on one method and whose storage is on another method does not match.

Output rules:

without method-level filters — one line per entry, columns ID | STATUS | CRITICALITY | TITLE;
with at least one method-level filter — one line per matching method, columns ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE, where SECTION is auth_methods or recovery. The matched value (label, via, storage) is appended as an extra column.

Sorting: by ID, then by section (auth_methods first), then by the position in the list. An empty result prints a "nothing found" message and the exit code is 0.

catalog children ID

Displays entries that reference ID through via.

Output: ID | TITLE | STATUS | SECTION | TYPE.

catalog new [options]

Creates a new entry.

Options:

--service STRING (required)
--title STRING (required)
--criticality critical|useful|trivial (required)
--kind STRING
--method "type:key=value,..." (repeatable)
--recovery "type:key=value,..." (repeatable)

There is no --description option.

Method formats:

--method "password:storage=vault1,factor=first,role=main,label=pw-a,rotation_days=365,rotated=2025-06-01"

Allowed keys for --method: storage, via, label, rotation_days, rotated, and additionally factor and role.
Allowed keys for --recovery: storage, via, label, rotation_days, rotated. Passing factor or role to --recovery is an error.

Values contain no commas. The note key is set only through the dialog or by editing the file. Command-line values are explicit names, never numbers.

Defaults when factor or role are omitted:

factor is taken from the type table; for other it is first if it is the first method of the entry, otherwise second;
role is alternative when an earlier method of the same entry (in command-line order) has the same effective factor, otherwise main.

Interactive dialog (without --no-input):

required service, title and criticality (numbered, no default), optional kind;
then the sign-in method loop:
 1. show the numbered list of auth_methods types; the user enters a number (an empty Enter ends the loop);
 2. ask factor (numbered), the default comes from the type table;
 3. ask role (numbered), the default is alternative if the entry already has a method with the same factor, otherwise main;
 4. ask the binding per the type table: storage as a numbered vault menu with the default derived from the criticality (critical→1, useful→2, trivial→3), via as an ID whose existence is checked at input time, label as non-empty text, note as non-empty text for other;
    passkey: ask storage (numbered, an empty Enter skips it) and label (an empty Enter skips it); at least one of the two must be given, otherwise the questions are repeated;
    hardware_key: only label is asked; there is no storage question and no rotation questions;
 5. for methods that have storage: optional rotation_days and rotated (the input today substitutes today's date);
 6. repeat.
Then the question "Add recovery methods?" (default: no). If yes — the same kind of loop with the numbered recovery types: no factor or role questions, recovery_codes asks storage and the optional rotation fields, sms asks label, account_recovery asks via, other asks note.
At the end a summary is shown with the confirmation "Create the record? [Y/n]".

With --no-input all required parameters must be given on the command line. Missing --service, --title or --criticality gives exit code 1.

The new command writes factor and role explicitly for every entry of auth_methods. recovery: [] is written when the section is empty.

catalog show ID

Prints the whole entry. Read-only: nothing is written and no validation report is printed.

Exit codes:

0 — success
1 — the entry does not exist or cannot be read
2 — invalid arguments

The output contains all the fields of the entry: id, title, service, kind, status, criticality, created, the archive block (date and reason) for archived entries, notes, and then the sections auth_methods and recovery.

Each method is one line in the form [N] type key=value ..., where N is the zero-based index of the method within its section (the same numbering as in the messages of validate, see "Method Indexes (zero-based)"). The keys are printed in the key order of the schema; the values of the fields that are present are shown.

An empty section prints (none).

The fields that are not defined by the schema (the warning W01) are printed too, after the known ones: key: value on the top level and key=value inside a method line. Nothing that is stored in the entry is hidden from the user.

Example:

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
  [0] password factor=first role=main storage=vault2 label=pw-main
  [1] totp factor=second role=main storage=vault2
recovery:
  [0] recovery_codes storage=vault2

catalog edit ID [options]

Edits an entry. The options are all optional:

--title TEXT
--service TEXT
--kind TEXT
--criticality critical|useful|trivial
--notes TEXT
--add-method SPEC (repeatable)
--add-recovery SPEC (repeatable)
--replace-method N SPEC (repeatable)
--replace-recovery N SPEC (repeatable)
--remove-method N (repeatable)
--remove-recovery N (repeatable)

Exit codes:

0 — success
1 — the entry does not exist, cannot be read, the edited entry has errors, or the confirmation was refused
2 — invalid arguments (an empty --title or --service, an invalid --criticality, an index out of range, the same index given twice, or an index given both in a remove and in a replace option)

The options:

--kind and --notes with an empty string clear the field (the key is removed from the file). An empty --title or --service and an invalid --criticality give exit code 2.
--add-method and --add-recovery add a method. The SPEC has exactly the syntax and the limits of --method and --recovery of new: type:key=value,key=value, the same keys, no commas in the values.
--replace-method N SPEC and --replace-recovery N SPEC replace the method with the index N by SPEC as a whole. The old method is not carried over: its fields, including the note and the unknown fields, are lost.
--remove-method N and --remove-recovery N remove the method with the index N.
Every N is the zero-based index in the entry before the edit, so several replace and remove options in one command do not shift each other. The same N given twice, in both a remove and a replace option, or an N out of range, gives exit code 2.

The fields that no option can change: schema_version, id, status, created, archive. The status is changed only by archive. An archived entry can be edited; its archive block stays as it is.

The order of application: the replacements and the removals are applied by the original index, then the additions are appended at the end of their section in the order of the command line.

A method that is added or replaced and has no factor or role gets the defaults of new: the factor comes from the type table (for other: first if the entry has no earlier methods, otherwise second), the role is alternative when a preceding method of the resulting list has the same effective factor, otherwise main.

What the command does:

Refuses (exit code 1) if the entry does not exist or cannot be read.
With no change option at all, the dialog below starts; under --no-input this gives exit code 2.
The new entry is built in memory. The unknown fields (W01) of the entry and of the methods that are not replaced are preserved unchanged. The error-level checks (the E codes) of the new entry are run, including E12 for via. On any error the message is printed, nothing is written and the exit code is 1.
A summary of the changes is printed (field: old value, new value; the methods that were added, replaced or removed, each in the one-line form of show). In the normal mode the question "Apply? [Y/n]" (the default is yes) follows; under --no-input there is no question, but the summary is printed anyway. On "no" nothing is written and the exit code is 1.
The entry is written atomically under the same file name (the key order of the schema, the dates as quoted strings), then the validation report is printed.

Dialog (normal mode, no change options)

The entry is shown as by show, then the menu "Edit actions" is shown (numbers 1 to 11, see "Numbered Menus"). The chosen action is executed in memory, then the menu is shown again; an empty Enter finishes.

Actions 1 to 5 (title, service, kind, criticality, notes): the prompt shows the current value in brackets as the default, an empty Enter keeps it. For kind and notes the input - clears the field. The title and the service must stay non-empty. The criticality is a numbered menu whose default is the current value.
Actions 6 and 9 (add): the same sub-dialog as the loops of new (the type menu, factor, role, the binding, the rotation fields). The note is asked only for the type other, where it is required, exactly as in new.
Actions 7 and 10 (replace): the user picks a method by its displayed index, then the same sub-dialog as for add runs; the old method is replaced as a whole.
Actions 8 and 11 (remove): the user picks a method by its displayed index and confirms "Delete the method? [y/N]".
The displayed lists of the methods use the zero-based indexes of show and validate; only the displayed indexes are accepted, anything else is asked again. The list is shown again after each action.
Finishing without changes prints a "no changes" message, writes nothing and gives exit code 0.

Notes about the fields

The key note cannot be given on the command line: --add-method "other:note=..." and --replace-method are refused with exit code 2. For the types that require a note (only other) the method must be added through the dialog, where the note is asked. A replaced method's old note is not carried over: the method is replaced as a whole.
The unknown fields (W01) are preserved by edit: the unknown fields of the entry and of the methods that are not replaced stay in the file unchanged. (The fields description, ext and required are never written by the tool.)

catalog archive ID [--reason TEXT] [--neutralized]

Archives an entry:

Aborts if the entry does not exist, is already archived, or cannot be read.
Gets the reason from --reason or prompts for it interactively.
Prompts: "Has the password been replaced with a placeholder and the record's secrets moved to vault3? [y/N]" Alternatively, use the --neutralized flag.
Updates the entry:
Sets status: archived.
Sets criticality: trivial.
Adds an archive block containing date and reason.
If the previous criticality was not trivial, appends the literal text  (previous criticality: X) to the reason, where X is the previous criticality.
If confirmed:
Changes all storage values to vault3.
Removes the label field from password methods.
Sets rotated to today's date for the password method.
Methods without storage (e.g. hardware_key, sms) are not touched.
Atomically writes <id>.archived.yaml, then deletes <id>.yaml.
Prints a validation report and the W04–W08 warning block for the entry.
catalog delete ID [--confirm ID]

Deletes an entry:

Aborts if the entry does not exist or if the catalog contains unreadable files.
Aborts if the entry is referenced through via by any other entry (regardless of status or section). The list of references is printed: ID, status, section and method type.
Displays information about shared labels. A label is shared if the same label value appears in any method, of any type, in any section, of another entry. For each case the label, the other entry ID, the section and the method type are printed.
Reminds the user to manually delete secrets from storage.
Confirmation: in the normal mode the user retypes the ID; under --no-input the parameter --confirm ID is required and must equal the ID — without it the exit code is 1 and nothing is deleted.
Deletes the file and prints a validation report.

Reports (Stage 3)

`catalog report NAME [options] [filters]` prints a read-only table about the catalog. It never writes anything: no file is changed, no `commit()` is made, no `<name>.prev` is created, and in the encrypted mode no plaintext reaches the disk. The output goes to the terminal only — and the terminal history is a known risk.

The names of the reports: `count`, `created`, `auth-methods`, `recovery`, `vaults`, `sms`, `phones`.

Every report accepts the filters of `find`: `--status`, `--criticality`, `--kind`, `--service`, `--text` (record level) and `--method`, `--label`, `--via`, `--storage` (method level). All filters combine with AND. A report includes every status unless `--status` is given. In the method-based reports (`vaults`, `sms`, `phones`, `count --by method-type|storage`) the method-level filters select methods; in the other reports they select records that have at least one matching method. Unreadable records are skipped by every report; when there are any, the output starts with the line `unreadable records skipped: N`.

The output is a table: a header line, then rows, the columns separated by ` | ` and padded to the widest cell. The values are never truncated, an empty value is `-`, dates are `YYYY-MM-DD`. An empty result prints a "nothing found" message and the exit code is 0. Invalid parameters give exit code 2, a refusal or an unusable catalog exit code 1.

`count`

Options: `--by service|kind|status|criticality|method-type|storage` (required).

Columns: `VALUE | COUNT`. The rows are sorted by `COUNT` descending, ties by value ascending. A record without `kind` counts under `(no kind)`. `method-type` counts the methods of both sections by type, `storage` counts the methods that have `storage`, by vault. For `service` and `kind` a note is printed before the table: the values are counted exactly as written, so the result depends on the user spelling them consistently (no normalization, no duplicate detection). The last line is `total: N`.

Example (fictional data):

VALUE | COUNT
forum       | 2
examplebank | 1
gmail       | 1
total: 4

`created`

Options: `--created-before D`, `--created-after D`, `--order oldest-first|newest-first`.

Columns: `ID | CRITICALITY | CREATED | AGE_DAYS | TITLE`. The bounds are strict (`created < D`, `created > D`) and can be combined; without either, all records are listed. `D` is an ISO date, otherwise exit code 2. `AGE_DAYS` is today minus `created` — the age of the record in the catalog, see "The Meaning of `created`". The default order is `oldest-first`, ties by ID.

Example (fictional data):

ID | CRITICALITY | CREATED | AGE_DAYS | TITLE
forum-a1b2 | trivial     | 2022-01-10 | 1786     | Old forum account
bank-x7k2  | critical    | 2023-06-15 | 1265     | Main bank
gmail-m3q9 | useful      | 2024-03-01 | 1005     | Personal Gmail

`auth-methods`

Options: `--order most-first|fewest-first`.

Columns: `ID | CRITICALITY | COUNT | TYPES`. `COUNT` is the number of items in `auth_methods`, `TYPES` is the comma-separated list (no spaces) of the type names exactly as stored, in file order, repeats repeated (`password,password,totp`); an empty section prints `(none)`. The default order is `most-first`, ties by ID. The record-level filter `--criticality` restricts the rows to the chosen criticality.

Example (fictional data):

ID | CRITICALITY | COUNT | TYPES
bank-x7k2  | critical    | 2     | password,sso
forum-b7c3 | trivial     | 2     | sms,hardware_key
gmail-m3q9 | useful      | 2     | password,totp
forum-a1b2 | trivial     | 1     | sms

`recovery`

Options: exactly one of `--has` or `--none`, and `--type TYPE` (only together with `--has`).

Columns: `ID | CRITICALITY | TYPES`. `--has` keeps the records with at least one `recovery` method, `--none` keeps the records whose `recovery` is absent or empty (`TYPES` is `(none)`). `--type TYPE` keeps the records having a recovery method of that type. `--has` and `--none` together, neither of them, or `--type` with `--none` give exit code 2. Sorted by ID.

Example (fictional data):

ID | CRITICALITY | TYPES
forum-b7c3 | trivial     | sms
gmail-m3q9 | useful      | recovery_codes

`vaults`

Options: `--method TYPE` (default `password`).

Columns: `ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | ROTATION_DAYS`. One row per method that has `storage`, in both sections, of the type given by `--method`; a type that cannot have `storage` (that is `hardware_key`) gives exit code 2. Sorted by vault (`vault1`, `vault2`, `vault3`), then ID, then section (`auth_methods` first), then position.

Example (fictional data):

ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | ROTATION_DAYS
bank-x7k2  | critical    | vault1 | password | pw-main | -          | -
gmail-m3q9 | useful      | vault2 | password | pw-main | 2025-01-01 | 365

`sms`

Options: `--label X` (the label is the phone identifier; the catalog stores no phone numbers). The option `--method` is not accepted (exit code 2).

Columns: `LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE`. One row per `sms` method, in both sections, sorted by `LABEL`, then ID, section and position. `FACTOR` and `ROLE` are shown only for the methods of `auth_methods` (the effective values, with the `*` and `?` marks) and are `-` for `recovery`; they are output only and take no part in any analysis.

Example (fictional data):

LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE
phone-main | forum-a1b2 | trivial     | auth_methods | second | alternative
phone-main | forum-b7c3 | trivial     | auth_methods | second | alternative
phone-main | forum-b7c3 | trivial     | recovery     | -      | -

`phones`

Options: none. The option `--method` is not accepted.

Columns: `LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL`. Groups the `sms` methods by `label`. `RECORDS` is the number of **distinct** records (a record with `sms` in both sections counts once), and the three last columns split it by the criticality of the record. Sorted by `RECORDS` descending, ties by label. The report shows what is exposed if a SIM is lost or intercepted; `--status active` restricts it to the live accounts.

Example (fictional data):

LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL
phone-main | 2       | 0        | 0      | 2

Audit (Stage 3)

`catalog audit [--details CODE ...|all] [--strict]` checks the records against the security views of the user. It is not `validate`: it does not check the format, and its codes (`A01` to `A08`) never mix with the `E**` and `W**` codes. It is read-only, like `report`: nothing is written, nothing is committed, no `<name>.prev` is created and no plaintext reaches the disk in the encrypted mode.

The output starts with two lines that are always printed: `archived not checked: N` and `unreadable records skipped: N`. Archived records are not checked by `audit` (the only exception is A04, which compares a record with its archived parent).

Without `--details` the table `CODE | CHECK | STATUS | FINDINGS` is printed (`FINDINGS` is the number of findings), ordered `OK`, `WARNING`, `ALERT` (ties by code), and the last line is the summary `OK n, WARNING n, ALERT n`.

With `--details` the table is replaced by one block per requested code (`all` means every code; an unknown code gives exit code 2), in the same order. Each block starts with the header `CODE CHECK STATUS`, then its findings (`WARNING` findings first, `ALERT` findings last), and the summary line comes last. Every finding carries its own status; the status of a check is the worst of its findings, `OK` when it has none.

Exit codes:

0 — no `ALERT` (with `--strict`: no `WARNING` either)
1 — at least one `ALERT` (with `--strict`: at least one `WARNING` too)
2 — invalid parameters (an unknown code in `--details`)

Example (fictional data):

archived not checked: 1
unreadable records skipped: 0
CODE | CHECK | STATUS | FINDINGS
A03  | Criticality against storage                  | OK      | 0
A07  | Dependency cycles                            | OK      | 0
A08  | Too many dependents                          | OK      | 0
A01  | Critical record without recovery             | WARNING | 1
A06  | Overdue rotation                             | WARNING | 1
A02  | Critical record without a main second factor | ALERT   | 1
A04  | Criticality against the via parents          | ALERT   | 1
A05  | Password label shared between records        | ALERT   | 1
OK 3, WARNING 2, ALERT 3

The Checks A01 to A08

A01 — Critical record without `recovery` (OK, WARNING)

An active record with `criticality: critical` whose `recovery` is absent or empty. A finding means that a critical account has no way back in if the main credential is lost. What to do: add a recovery method (`edit --add-recovery`, or the dialog of `edit`): a recovery code set in a vault, a backup e-mail, or an SMS recovery. A record that needs no recovery (because the second factor is the job of the identity provider, for example) can be left as it is — the check only reports.

A02 — Critical record without a main second factor (OK, WARNING, ALERT)

For the active `critical` records. The record is **exempt** if it has at least one first-factor method and all of them are `sso` (the provider takes care of the second factor); a `passkey` alone is not enough. An `ALERT` means that the record has no method with the effective factor `second` and the effective role `main`: a single stolen password opens the account. What to do: add a real second factor (TOTP, a hardware key, a code delivered to another account) with the role `main`.

A `WARNING` here means that some method of the record has the role `alternative` — that is, one of several interchangeable ways to pass the same factor. **Many `WARNING` findings of A02 are expected by design**: every `alternative` method is reported, because every alternative way in is a way an attacker can use. The warning is a reminder, not an error.

Independently of that, the methods whose `factor` or `role` is absent in the file form a "suspicious" block, which is shown first in the details with the hint to add `factor` and `role` with `edit`; a record with such methods gets at least a `WARNING` (never an `ALERT` from this alone). The effective (default) values are used in the calculation above, and a method of the type `other` without `factor` has an unknown factor and counts as neither first nor second.

A03 — Criticality against `storage` (OK, WARNING, ALERT)

Every method that has `storage`, in both sections, of the active records, is compared with the criticality of its record. The vaults are ranked `vault1` (the strongest) above `vault2` above `vault3`, and the criticality requires `vault1` for `critical`, `vault2` for `useful` and `vault3` for `trivial`. A `storage` below the required level is an `ALERT` (a critical account kept in a lower vault), a `storage` above it is a `WARNING` (a trivial account kept in a stronger vault than it needs). What to do: move the secret to the vault that matches the criticality, or lower the criticality of the record to what it really is.

A04 — Criticality against the `via` parents (OK, WARNING, ALERT)

For every active record C and every method of C (both sections) with a `via` P, where P exists and is readable. If the criticality of P is lower than the criticality of C, the finding is an `ALERT`: C depends on an account that is weaker than C itself, so compromising P compromises C. If it is higher, the finding is a `WARNING` (the dependency is stronger than needed). If they are equal, there is no finding. An archived P is compared by its stored criticality (normally `trivial`, so an active record that depends on it is normally an `ALERT`); archived C are not checked, and a `via` that points to a missing or unreadable record is skipped. What to do: make the dependency chain consistent — move the important accounts into `vault1`, or remove the unnecessary `via`.

A05 — Password label shared between records (OK, WARNING, ALERT)

Groups of `password` methods that have a `label`, over the active records, by the label value. A group with two or more distinct records is a finding: an `ALERT` if any record of the group is `critical`, otherwise a `WARNING`. A shared password label means that one password (or one leaked password entry) opens several accounts. What to do: give each account its own password label, or move the shared secret into a vault that the accounts do not share. The labels of `sms` and `hardware_key` methods are not considered — a shared phone or key is expected, see the `phones` report.

A06 — Overdue rotation (OK, WARNING)

Methods that have `storage`, `rotation_days` and `rotated`, in the active records. The due date is `rotated` plus `rotation_days` days, and the method is overdue when the due date is strictly before today. A finding means that a secret is used longer than its own rotation period. What to do: change the secret and update `rotated` (or replace the method without the rotation fields if the period does not apply). The methods without the rotation data are not reported.

A07 — Dependency cycles (OK, WARNING, ALERT)

Cycles in the `via` graph over the active readable records (the edges with an archived or unreadable end are ignored). Every group of records that reach each other is one finding: an `ALERT` if any member is `critical`, otherwise a `WARNING`. A cycle means that the trust of the group has no root outside the group, and the weakest member decides the strength of all. What to do: break the cycle — move one `via` to another account or remove it.

A08 — Too many dependents (OK, WARNING)

For every active record with a limit in `A08_MAX_DEPENDENTS` for its criticality: the number of active records that depend on it directly or transitively. A count **greater than** the limit is a `WARNING` (the limits are 10 for `critical` and 20 for `useful`; `trivial` has no limit). The finding means that one anchor account carries too many records: it is a single point of failure and a single target for an attacker. What to do: spread the dependencies over several accounts, or lower the criticality of the anchor if it is not really that important.

Exporting the Graph for Obsidian

`catalog export-graph DST_DIR` writes the dependency graph as Markdown files for an [Obsidian](https://obsidian.md/) vault. There is no default path: `DST_DIR` is given on the command line and must exist and be a directory (its content is not checked). The files are written into the folder `DST_DIR/Obsidian_chart`; if that folder already exists, the command refuses (exit code 1) and points to `--clean`. These cheap checks come before the passphrase request.

The flow:

In the encrypted mode the passphrase is requested; in the plain-folder mode there is no passphrase.
A warning is printed (see below).
The user types the word `export` (lower case). This is always interactive: `--no-input` does not bypass it, without a terminal the exit code is 1, and anything else aborts with exit code 1 and nothing is created. In `shell` the word is replaced by a repeated passphrase (see "The `shell` Amendment").
The folder `Obsidian_chart` is created, then the empty marker file `.catalog-graph`, then the files. The files are written directly (no temporary files), in UTF-8 with `\n`.
The number of files written and the path are printed.

Example (fictional data):

Type 'export' to confirm: Exported 4 files to: /home/user/vault/Obsidian_chart

⚠️ **Warning: `export-graph` writes plaintext.** The exported files are a map of all your accounts: the IDs (they contain the service slug), the criticality tags and the dependencies. They hold no titles, notes, storages, labels, phones or secrets — but they still show the whole structure of your accounts to anybody who reads them.

Do not put the export into a synchronized folder (Syncthing, cloud storage, a shared directory) unless that is exactly what you want. The files are written in plaintext on the disk.

The same caution as for `decrypt-catalog` applies on Android: the export is not forbidden by the code, but the storage of the application may not be encrypted there, so do not export a real catalog into unencrypted storage on Android. The export was not tested there.

The Content of the Files

One file `<id>.md` per record, active and archived. The content is only the following:

the first line: the tags separated by a space — `#critical`, `#useful` or `#trivial` by criticality, plus `#archived` for an archived record (an unreadable record gets `#unreadable` alone);
if the record is a parent: an empty line, then one line `- [[child-id]]` for every record that references it via `via` in either section, each child once, sorted by ID. The link is written in the parent so that the arrow of the graph goes from the parent to its children;
a record without children and without parents has only the tag line.

Example (fictional data), the file `gmail-m3q9.md`:

#useful

- [[bank-x7k2]]

The tags are written in the text, not in front matter. A `via` that points to a missing record is ignored, and the records that depend on nothing and on which nothing depends appear as unlinked nodes.

The tool does not create or change the `.obsidian` folder. The graph colors can be configured by the user in [Obsidian](https://obsidian.md/) (Graph view, groups by tag) if that is wanted; the tool itself only writes the tags and the links.

`export-graph --clean DST_DIR`

Removes the folder `DST_DIR/Obsidian_chart`; nothing else in `DST_DIR` is touched. The command does not open the catalog and asks for no passphrase.

It refuses (exit code 1) if the folder does not exist, is a symbolic link, or does not contain the marker file `.catalog-graph` (the message says that it is not an export folder and has to be deleted by hand).
It prints a summary `N md files, M other files` (the marker is not counted) and the warning below.
It asks "Delete? [y/N]"; under `--no-input` the flag `--yes` is required, otherwise the exit code is 1.
For every regular file it overwrites the whole length with random bytes (`os.urandom`, in chunks), flushes and `fsync`s it (if supported), renames it to a random name in the same folder and deletes it. Symbolic links are deleted without being followed, and the folders are renamed to random names and removed bottom-up, the target folder last.
An error on one file does not stop the rest: the files that could not be processed are listed and the exit code is 1, otherwise 0.

Example (fictional data):

4 md files, 0 other files
Warning: the overwriting of the files is best-effort: it is not guaranteed on SSD and flash storage and on journaling or copy-on-write file systems. The traces in the cache of Obsidian and in the synchronization tools are not touched.
Delete? [y/N] The export folder was removed: /home/user/vault/Obsidian_chart

⚠️ **Warning: `--clean` overwrites the files best-effort.** The overwriting of a file is not guaranteed to erase its content on SSD and flash storage, and it is not guaranteed on journaling or copy-on-write file systems: the old blocks may stay on the medium and can be read again with a low-level tool. The traces that [Obsidian](https://obsidian.md/) keeps in its own cache outside the vault folder and the traces of the synchronization tools are **not touched at all** by this command. Removing the export folder therefore does not guarantee that the map of your accounts is gone.

Settings

All the tunable constants of the tool live in `catalogtool/settings.py`. They are plain module-level constants: they are not read from `.env`, not from the environment and not from the command line. If a value is ever made configurable, only this file changes. No new keys were added to `.env`.

Constant	Value
SESSION_TIMEOUT_SECONDS	420 (7 minutes of inactivity in `shell`)
PASSPHRASE_MIN_LENGTH	20 (the hard minimum of the passphrase)
PASSPHRASE_WARN_WORDS	6 (the warning for fewer words)
A08_MAX_DEPENDENTS	{"critical": 10, "useful": 20, "trivial": None} (`None` means no limit)
EXPORT_DIR_NAME	"Obsidian_chart"
EXPORT_MARKER_NAME	".catalog-graph"
DECRYPT_DIR_NAME	"Catalog_decrypted" (the shell form of `decrypt-catalog`)

Examples

bash
# Create the catalog directory
mkdir -p ~/my-catalog
echo "CATALOG_DIR=~/my-catalog" > catalog-scripts/.env

# Validate the catalog
python catalog.py validate

# Create an entry interactively
python catalog.py new

# Create an entry without interactive prompts
python catalog.py new --no-input \
  --service gmail \
  --title "Personal Gmail" \
  --criticality useful \
  --method "password:storage=vault2,label=pw-main,rotation_days=365,rotated=2025-01-01" \
  --method "totp:storage=vault2" \
  --recovery "recovery_codes:storage=vault2"

# Find all banks with critical criticality
python catalog.py find --kind bank --criticality critical

# Find every method that uses the label phone-main
python catalog.py find --label phone-main

# Show entries referencing gmail-m3q9
python catalog.py children gmail-m3q9

# Show a whole entry (read-only)
python catalog.py show gmail-m3q9

# Edit a field of an entry without a dialog
python catalog.py edit gmail-m3q9 --no-input --notes "personal address"

# Add a sign-in method (the index is zero-based)
python catalog.py edit gmail-m3q9 --no-input --add-method "totp:storage=vault2"

# Replace the second sign-in method (index 1) and remove the third one (index 2)
python catalog.py edit gmail-m3q9 --no-input \
  --replace-method 1 "sms:label=phone-main" \
  --remove-method 2

# Edit an entry through the dialog
python catalog.py edit gmail-m3q9

# Archive an entry with a reason
python catalog.py archive gmail-m3q9 --reason "no longer used" --neutralized

# Delete an entry with confirmation
python catalog.py delete forum-a1b2 --confirm forum-a1b2

# Stage 3: reports (read-only)
python catalog.py report count --by service
python catalog.py report created --order oldest-first
python catalog.py report auth-methods --order most-first
python catalog.py report recovery --has
python catalog.py report vaults --method password
python catalog.py report sms --label phone-main
python catalog.py report phones --status active

# Stage 3: the audit (read-only)
python catalog.py audit
python catalog.py audit --details A01 A02
python catalog.py audit --details all --strict

# Stage 3: the graph export for Obsidian
mkdir -p ~/my-vault
python catalog.py export-graph ~/my-vault

# Stage 3: the removal of the export
python catalog.py export-graph --clean ~/my-vault

Encrypted Mode Commands (Stage 2)

catalog encrypt-catalog SRC_DIR DST_FILE

Creates the encrypted catalog. `SRC_DIR` is a plain-folder catalog, `DST_FILE` is the encrypted file to create; `--catalog` is ignored (the command takes its own paths).

The source folder is validated first: the errors (E codes) stop the command, the warnings are shown. Unreadable files are errors. The destination must not exist yet.

The new passphrase is asked (entered twice, see the passphrase rules below). Only the record files go into the encrypted file; the other files of the folder are not touched. The file is written and then verified: every file is decrypted and compared with the content in the folder.

In the normal mode the tool then offers to delete the source record files. Type the word `delete` (lower case) to confirm; anything else keeps them. Only the included record files are deleted, and the folder is removed only when it is empty afterwards. Under `--no-input` nothing is offered and nothing is deleted.

Finally a reminder is printed: deleting does not erase the data on SSD and flash storage, and the copies elsewhere remain.

An empty source folder gives an empty encrypted catalog. This is the documented way to create a new catalog; there is no `init` command.

bash
# Create a new encrypted catalog
mkdir -p ~/my-catalog
python catalog.py encrypt-catalog ~/my-catalog ~/my-catalog.age

catalog decrypt-catalog SRC_FILE DST_DIR

Writes the decrypted records into a folder. `SRC_FILE` is the encrypted file, `DST_DIR` is the folder to write; `--catalog` is ignored.

`DST_DIR` must exist and be empty, otherwise the command refuses. The passphrase is asked, then the user has to type the word `decrypt` (lower case). This confirmation is always interactive: `--no-input` does not bypass it, and without a terminal the exit code is 1. Before the confirmation a warning is printed that the records will be written to disk in plaintext. The source file is not changed.

⚠️ The records are written in plaintext: with real data do not use this command on Android, where the storage of the application may not be encrypted. Inside `shell` the command has another form — see "The `shell` Amendment (Stage 3)".

catalog change-passphrase

Changes the passphrase of the encrypted catalog. The catalog is opened with the current passphrase, then the new one is asked (entered twice).

The file is written with the new passphrase. `<name>.prev` is **not** deleted: after the change it holds the state before the change, encrypted with the **old** passphrase, so it can still be opened with the old passphrase. A later save in a new session replaces it with a state encrypted with the new passphrase.

A reminder is printed: if the old passphrase was compromised, `<name>.prev` and every other old copy of the file stay readable with it.

catalog shell

Opens a session: the catalog is opened once (one passphrase) and the commands are then read in the command-line syntax above, without `--catalog`, and executed in the same process.

The session accepts the commands of the list above and `change-passphrase` (and, since stage 3, `report`, `audit`, `export-graph` and `decrypt-catalog` — see "The `shell` Amendment (Stage 3)"). It refuses `encrypt-catalog` and `shell`. Exit with `exit`, `quit` or Ctrl+D. In the plain-folder mode it works without a passphrase.

**Timeout: 7 minutes of inactivity** (`SESSION_TIMEOUT_SECONDS = 420`). The timer is held while a command runs and restarted after it. On expiry the catalog and the passphrase are dropped from memory; the next command asks for the passphrase again and opens the catalog again (a new session). After a failed write the in-memory state is discarded and reloaded from the disk.

The `shell` Amendment (Stage 3)

The session now accepts the commands of stages 1 and 2, plus `change-passphrase`, `report`, `audit`, `export-graph` (also with `--clean`) and `decrypt-catalog`. It still refuses `encrypt-catalog` and `shell`.

**The repeated passphrase.** Before `export-graph` (not `--clean`) and before `decrypt-catalog` in `shell`, the passphrase is requested again (`getpass`, no echo) and compared in constant time (`hmac.compare_digest`) with the one held in memory; the catalog is not decrypted again. A mismatch refuses that command only — the session goes on and the number of attempts is not limited. Without a terminal the command is refused. The confirmation words `export` and `decrypt` are **not** asked in `shell`; the warnings are still printed.

**The shell form of `decrypt-catalog`:** `decrypt-catalog DST_DIR` (no `SRC_FILE`, the source is the open catalog). `DST_DIR` must exist (its content is not checked); the folder `DST_DIR/Catalog_decrypted` is created and the record files are written into it by the rules of the plain-folder mode; if that folder exists, the command refuses. No marker is written. The form outside `shell` (`decrypt-catalog SRC_FILE DST_DIR`, an empty existing `DST_DIR`, the word `decrypt`) does not change.

In the plain-folder mode `export-graph` runs without a passphrase question (the warning and the word `export` stay), and `decrypt-catalog` refuses (the catalog is not encrypted).

The inactivity timer is held while a command runs, including during the prompts above.

Passphrase

The passphrase is the only secret. The rules:

The passphrase is asked only interactively (`getpass`, without echo) at every run of a command and at the start of a session. It is never taken from arguments, the environment, a file or the standard input. `--no-input` does not remove the request. Without a terminal the exit code is 1.

When the passphrase is created or changed it is entered twice and the entries must match. The hard minimum is 20 characters; a shorter one is rejected and asked again. The number of attempts is not limited.

Warnings without refusal:

fewer than 6 words (the separators are the space and the hyphen);
non-ASCII characters (ASCII is recommended, so that the phrase does not depend on keyboard layouts and Unicode forms);
leading or trailing whitespace.

The passphrase is not normalized and not trimmed.

The passphrase never appears in messages, tracebacks, logs or the shell history. It is not stored in the catalog, in KeePass or anywhere in digital form together with the catalog. Keep a spare copy offline only (for example on paper).

A wrong passphrase and a damaged file are not distinguished: the message is "wrong passphrase or damaged file", the exit code is 1, and nothing of the content is printed.

Operating Rules and Scenarios

Creating a catalog: make an empty folder, run `encrypt-catalog` on it, then work with the resulting file.

Copies and backups: the project makes no backups and does not move files. Keep at least one copy of the encrypted file off the main device and the passphrase offline. The encrypted file may be placed anywhere, including cloud storage, provided the passphrase is strong.

`.prev` and temporary files: `<name>.prev` lies next to the working file; the tool deletes the `*.tmp` files itself. If a synchronization tool picks up the folder, `*.tmp` should be excluded (as below).

Conflicting copies: the tool neither looks for them nor uses them. Any copy can be opened with `--catalog`. Replacing the file with an older valid version is not detected. Without the passphrase nobody can create a file that the tool accepts: a substituted file gives an open error.

Console and history: the command output reaches the terminal history; the values given as command-line options (for example the `--title` or `--notes` options of `edit`) reach the shell history, so the dialog is preferred for anything sensitive. The swap file and hibernation of Windows should be encrypted with operating system means. On Android the on-screen keyboard is outside the control of the tool; a keyboard without cloud features is preferable for the passphrase.

Android: do not use the plain-folder mode, `decrypt-catalog` or `export-graph` with real data.

Scenario	What happens and what to do
Lost device	The file is encrypted; the passphrase protects it. If the passphrase may be compromised, run `change-passphrase` elsewhere; the copies of the old file on other devices stay readable with the old passphrase
Compromised device (malware)	Reading the file from the disk gives nothing. Intercepting the passphrase or reading the memory is out of the model
Lost passphrase	Cannot be recovered; this is deliberate. Only the offline copy helps
Damaged file	Use `<name>.prev` (after a passphrase change it opens with the old passphrase) or your own copy. The reference tool `age` can decrypt the file too (`age -d`)
Mistake while editing	`<name>.prev` holds the state at the start of the session; replace the working file with it by hand. Do it right away: a save in a new session overwrites `<name>.prev`
Old passphrase compromised after a change	`<name>.prev` and all copies of the old file open with it; delete `<name>.prev` by hand if needed

Threat Model, Strength and Accepted Risks

In the model: malware that reads files on disk; leak or loss of a copy of the file; loss of a device; network attacks (the tool makes no network connections).

Out of the model: malware that is active while the passphrase is typed or while the catalog is in memory (keylogger, reading the process memory); the swap file and hibernation of the operating system; a targeted intrusion. Python does not guarantee that memory is wiped: on exit and on timeout the references are dropped, the bytes are not overwritten. This is an accepted risk.

Strength: the file can be attacked offline, so its strength is the strength of the passphrase. scrypt slows the guessing down but does not replace length. The catalog holds no secrets: a leak reveals the map of your accounts, not access to them.

No assumption is made about the protection of the device. The protection of the catalog does not depend on the encryption of the device storage or on the screen lock. Consequence: the plain-folder mode, `decrypt-catalog` and `export-graph` write plaintext to storage that may be unencrypted; with real data they must not be used on Android.

Synchronization

Recommended .stignore configuration for Syncthing:

*.tmp


This excludes temporary files created during atomic writes (.<name>.tmp).

Security (Stage 2)

Secrets must never be included in entries: there are no fields for passwords, TOTP secrets, etc. The notes and note fields must not contain secrets either.

A label is an opaque name, never a real number or a secret.

The utility does not display entry contents except for the fields explicitly specified by commands. show prints the whole entry on request, and edit always prints a summary of its changes before writing.
In the encrypted mode the records exist in plaintext only in the memory of the running process. The plain-folder mode, `decrypt-catalog` and `export-graph` write plaintext to the disk: use them with test data only, and never on Android with real data.
The passphrase is asked only through `getpass`, never from the arguments, the environment, a file or the standard input. It never appears in the output, the logs, the tracebacks, the temporary files or the history.
No logs are written and no temporary files are created outside the directory of the catalog file.
No network connections are made.

Development

Running Tests

bash
cd catalog-scripts
python -m unittest discover

Syntax Check

bash
python -m compileall catalog-scripts

Dependencies

Standard library only, plus PyYAML (using yaml.SafeLoader, without libyaml) and `pyrage` (only for the encrypted mode, imported in exactly one file: `catalogtool/protect/age_cipher.py`).

Verification on Devices

The open items of the specification are checked on the devices by hand. Run the commands below on every device where the catalog is used and note the results.

1. The version of `pyrage` on the device:

bash
pip show pyrage


2. `getpass` without echo in Termux (the passphrase must not be visible while it is typed):

bash
python -c "import getpass; print('OK', len(getpass.getpass('Passphrase: ')))"


3. `os.fsync` in the Android shared storage (the command must not raise):

bash
python -c "import os; f=open('catalog.age','ab'); f.write(b''); f.flush(); os.fsync(f.fileno()); print('fsync OK')"


4. A catalog file of this scheme opens with the reference `age` binary (the passphrase is asked by `age` itself):

bash
age -d -p catalog.age > decrypted.json
head -c 120 decrypted.json; echo


The reference tool `age` is not needed by the utility; it is only the recovery tool for a damaged file. The `age` binary in Termux was not checked and is not needed.

License

This project is licensed under the GNU General Public License version 3 (GPL v3). See the `LICENSE` file for the full license text.
