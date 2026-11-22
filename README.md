Account Catalog — Stage 1 (revision 2)

A CLI utility for managing an account catalog. Stores account metadata, including authentication methods, recovery methods, criticality, and status.

⚠️ Important: Until Stage 2, the catalog is stored in plaintext. Use test data only. Real passwords and secrets must never be included in catalog entries.

Installation

bash
# Clone the repository
git clone <repo>
cd catalog-scripts

# Install dependencies
pip install -r requirements.txt
# or
pip install PyYAML


Configuration

The data catalog path can be specified using one of the following methods (in order of precedence):

Command-line argument: --catalog /path/to/catalog
Environment variable: CATALOG_DIR
.env file located next to catalog.py:
CATALOG_DIR=/path/to/catalog


The .env file is device-specific (paths differ between Windows and Android). Exclude it from synchronization. It stores the path only; encryption keys for Stage 2 must not be stored there.

Example .env setup:

bash
cp .env.example .env
# Edit CATALOG_DIR


The data directory must already exist — the utility does not create it.

Data Directory Structure

catalog/
  gmail-m3q9.yaml           # active entry
  bank-x7k2.yaml
  forum-a1b2.archived.yaml  # archived entry
  .stignore                 # user-created, contains: *.tmp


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
created	Creation date (YYYY-MM-DD)
auth_methods	Authentication methods (password, TOTP, SMS, SSO, passkey, ...)
recovery	Recovery methods (backup email, recovery codes, SMS recovery, ...)
archive	Archiving metadata (only for archived entries: date, reason)
notes	Free-form text

Removed fields

The fields description (top level), ext (top level) and required (inside a method) were removed in revision 2. They are no longer part of the schema:

they are now unknown fields and produce the warning W01 (not an error);
the tool never writes them any more;
there is no --description option for new any more.

The removal is deliberate: the catalog should hold as little extra detail as possible. Free text is only allowed in notes (entry level) and note (method level).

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

Dialog rules:

each menu prints its numbered list; only the digits from the list are accepted, anything else is rejected with a message and asked again;
a default value, if any, is shown in brackets and is accepted by an empty Enter;
an empty Enter in the type menu of a method loop ends that loop;
criticality has no default, so an empty Enter is not accepted there.

Command-line parameters always use explicit names, never numbers: --method "password:storage=vault1", --criticality critical, and so on.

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

# Archive an entry with a reason
python catalog.py archive gmail-m3q9 --reason "no longer used" --neutralized

# Delete an entry with confirmation
python catalog.py delete forum-a1b2 --confirm forum-a1b2

Synchronization

Recommended .stignore configuration for Syncthing:

*.tmp


This excludes temporary files created during atomic writes (.<name>.tmp).

Security (Stage 1)

Secrets must never be included in entries: there are no fields for passwords, TOTP secrets, etc. The notes and note fields must not contain secrets either.

A label is an opaque name, never a real number or a secret.

The utility does not display entry contents except for the fields explicitly specified by commands.
The catalog is stored in plaintext until Stage 2. Use test data only.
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

Standard library only, plus PyYAML (using yaml.SafeLoader, without libyaml).

License

This project is licensed under the GNU General Public License version 3 (GPL v3). See the `LICENSE` file for the full license text.
