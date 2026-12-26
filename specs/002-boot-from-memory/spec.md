# Feature Specification: Start our own Linux from memory and show a picture

**Feature Branch**: `002-boot-from-memory`
**Created**: 2026-12-26
**Status**: Draft (the maintainer has not read it yet)
**Input**: A current Linux kernel on the reader without installing it, and a first picture on the panel.

## Context

A current kernel has to be tried on the reader before anything is installed. The
bootloader can start an image from memory, so every attempt is undone by a
restart. The panel is the risky part: its voltage differs per unit.

## User scenarios

### Scenario 1 – first start, panel off (Priority: P1)

**Given** a reader in bootloader mode and a built kernel, **When** the owner
confirms the start, **Then** the kernel runs from memory, leaves the panel's power
off, and reports its log to the computer over USB.

### Scenario 2 – test picture (Priority: P2)

**Given** the owner's own backup and panel values, **When** they build and start
the picture, **Then** the reader checks the panel power chip, draws a test picture
and reports what happened.

### Scenario 3 – refuse to draw (Priority: P1)

**Given** panel values that are missing, or that do not match what the reader's
chip holds, **When** the picture system runs, **Then** it draws nothing, leaves
the panel's power off and says why.

### Scenario 4 – measure refreshes (Priority: P2)

**Given** the same private values as for the picture, **When** the owner builds and
starts the refresh test, **Then** the reader draws the picture, sends single refreshes
in the clean, the fast and the automatic mode with pauses between them, and reports how
long each one took. It stops drawing at the first error.

### Scenario 5 – go back (Priority: P1)

**Given** any of the above, **When** the time limit passes or the owner holds
power, **Then** the reader starts its own system as before.

## Requirements

- **FR-001**: Starting MUST only load an image into memory. The tools MUST NOT be
  able to write to the reader's storage.
- **FR-002**: Nothing is sent before the owner confirms explicitly.
- **FR-003**: The started system MUST NOT mount any part of the reader's storage
  and MUST set it read-only.
- **FR-004**: The system MUST restart on its own after a fixed time.
- **FR-005**: The panel voltage MUST come from the unit's own report. There is no
  default. It is checked for a plausible range, shown to the owner and confirmed by
  typing it. A missing or different value MUST stop the build or the drawing.
- **FR-010**: The device description in the kernel source keeps the panel switched
  off and sets no voltage. Only the picture's built copy changes that.
- **FR-006**: The waveform MUST be read from the owner's own backup at build time
  and MUST NOT be stored in any repository. Build results that hold it are private
  to the owner.
- **FR-007**: The panel MUST stay without power unless the picture or the refresh test
  was asked for. Every requirement for the picture holds for the refresh test.
- **FR-008**: Before drawing, the system checks the board, the power chip's
  settings and the temperature, and refuses outside the expected values.
- **FR-009**: A report over USB MUST be published before the panel is touched, so
  that a later failure can still be understood.

## Contracts

| Contract | Owned / consumed | Version | Spec location |
|---|---|---|---|
| Kernel, device tree and driver changes | consumed (GlassineOS/linux, branch `glassine/imx6sl-7.1`) | `c1e1ac327107` | that repository |
| Panel values file | owned | 1 (unversioned draft) | `001-backup` |

## Device scope and risk

Tolino Vision 3 HD only (board 60Q52). Nothing is flashed.

Failure modes: the kernel does not start (restart by holding power); the panel is
driven with a wrong voltage or left powered, which may damage it for good. The
second cannot be undone by a restart, so scenario 3 and FR-005 to FR-008 are
required, and each run needs the maintainer's go.

## Acceptance

Host tests: the image layout, the confirmation, the refusals. Emulator: the kernel
starts and runs our script (no panel). Hardware: supervised runs on the
maintainer's reader. Scenarios 1 and 2 ran once on 2026-12-26 with earlier,
hand-run steps; scenario 3's per-unit values are untested on a device.

## Out of scope

- Installing anything
- Touch, front light, Wi-Fi, suspend

## Success criteria

- **SC-001**: A restart after any run gives the reader's own system.
- **SC-002**: The test picture shows 16 distinguishable grey steps, unmirrored.
