# Feature Specification: Back up the reader's whole storage

**Feature Branch**: `001-backup`
**Created**: 2026-12-26
**Status**: Draft (the maintainer has not read it yet)
**Input**: "Before we change anything on the reader, get a full copy of its storage, without writing to it."

## Context

Nothing on the reader should change before its owner holds a complete copy. The
copy also holds the panel's own data (waveform and voltage), which later steps
need and which nobody else can supply.

## User scenarios

### Scenario 1 – make a verified copy (Priority: P1)

**Given** a reader in bootloader mode and the maker's official update file,
**When** the owner starts the backup and confirms, **Then** the reader starts a
small system from memory, shares its storage read-only, and the owner gets one
file that was read twice with identical results.

### Scenario 2 – the reads differ or the connection breaks (Priority: P1)

**Given** a running backup, **When** the two reads differ or the reader
disappears, **Then** the owner is told, and no file that looks like a good backup
is left.

### Scenario 3 – keep private data private (Priority: P1)

**Given** the owner chooses a place inside a git work tree, or one that already
holds a file, **When** the backup is started, **Then** it refuses before anything
is sent to the reader.

### Scenario 4 – learn the panel's values (Priority: P2)

**Given** a successful backup, **Then** the owner also has a report without serial
numbers and the panel values of this unit. If the reader does not report them,
the owner is warned and no values are made up.

## Requirements

- **FR-001**: The backup MUST NOT write to the reader's storage. The storage is
  shared read-only.
- **FR-002**: Nothing is sent to the reader before the owner confirms explicitly.
- **FR-003**: The kernel used to read the storage comes from an official update
  file that the owner supplies. No vendor file is shipped. The owner is warned if
  it differs from the one that was tried.
- **FR-004**: The storage MUST be read completely twice from the reader itself,
  not from a cache, and the two compared.
- **FR-005**: The backup file and everything derived from it MUST be readable by
  its owner only, MUST NOT overwrite an existing file and MUST NOT be written into
  a git work tree.
- **FR-006**: Serial numbers and network addresses MUST NOT appear in any output
  or report. (The backup itself holds them.)
- **FR-007**: The reader's disk is recognised by what the reader reports about
  itself on USB, never by an assumed disk name.
- **FR-008**: Panel values are recorded from this unit only. There are no default
  values.
- **FR-009**: Downloaded third-party programs are checked against a pinned hash.

## Contracts

| Contract | Owned / consumed | Version | Spec location |
|---|---|---|---|
| Panel values file (chip voltage, driven voltage, waveform size) | owned | 1 (unversioned draft) | this spec, used by `002-boot-from-memory` |
| Status page the backup system shows | owned | 1 (unversioned draft) | this spec |

## Device scope and risk

Tolino Vision 3 HD only (board 60Q52). Nothing is flashed or partitioned. The
reader runs from memory and holds no new data afterwards.

Failure mode: the small system does not start, or hangs. Escape route: hold power
for 15 to 20 seconds; the reader then starts as before. The way into bootloader
mode passes by the maker's recovery menu, whose entries can erase everything: the
instructions warn about it.

## Acceptance

Host tests with a simulated disk cover scenarios 1 to 4. Hardware: a supervised
run on the maintainer's reader. The manual steps ran once on 2026-12-26 with
identical reads; the tool itself has not run on a device.

## Out of scope

- Writing a backup back to the reader
- Other reader models

## Success criteria

- **SC-001**: The file's size equals the storage size the reader reports, and two
  reads give the same hash.
- **SC-002**: After the backup the reader starts its own system unchanged.
