# CLAUDE.md: GlassineOS/bootstrap-tolino-vision3hd

Bringing GlassineOS onto the Tolino Vision 3 HD (see `README.md`). So far: backup,
start from memory, test picture. No install.

- Nothing from a device or its maker goes in: no waveform, storage image, firmware,
  maker's kernel or ramdisk, status page, kernel log, serial number or MAC address.
  No built images and no busybox binary.
- VCOM is per unit. No code, test or text carries a unit's value as a setting or a
  default. Tests use invented values.
- The kernel's device tree never holds a panel voltage. A tree that switches the panel on
  must take the voltage from the unit's own power chip. Where the panel is off, only the
  picture's built copy changes that, after the typed confirmation.
- The tools must stay unable to write the reader's storage: bootloader commands are
  "read a variable" and "start from memory" only. `test/test_repo.py` checks this.
- Never run anything against a device, USB disk or bootloader without the
  maintainer's current go. `make check` needs none.
- Kernel source, device tree and driver changes belong in GlassineOS/linux, branch
  `glassine/imx6sl-7.1`.
- Python 3 standard library only. Executables in `tools/` have no extension.
- Say in README and pull requests what was tried on which device and when. A
  changed start script is untested until it has run again.
- Text: sentence case, simple English.
- Commits carry an `Assisted-by:` or `Co-Authored-By:` trailer. Never add
  `Signed-off-by`. Run `.glassine/org/scripts/safety-scan.sh --staged` before committing.
- Organization guidance for coding agents, including the project knowledge search
  (run `git submodule update --init` if the import below is missing):

@.glassine/org/AGENTS.md
