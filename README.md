Account Catalog — Stage 1 (revision 3)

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

Synchronization

Recommended .stignore configuration for Syncthing:

*.tmp


This excludes temporary files created during atomic writes (.<name>.tmp).

Security (Stage 1)

Secrets must never be included in entries: there are no fields for passwords, TOTP secrets, etc. The notes and note fields must not contain secrets either.

A label is an opaque name, never a real number or a secret.

The utility does not display entry contents except for the fields explicitly specified by commands. show prints the whole entry on request, and edit always prints a summary of its changes before writing.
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
