# EasyqMR development

Follow [CONTRIBUTING.md](CONTRIBUTING.md). Use English for code, UI, logs and documentation.

- Trace callers, saved projects, exports and tests before editing. Keep unrelated cleanup separate.
- Keep numerical routines in core independent of Qt and VTK. Share analysis logic across CLI and desktop.
- Specify units, array axis order and coordinate frames at boundaries. Check image and mask alignment after spatial changes.
- For fitting changes, compare known synthetic signals and failure statuses. Explain any change in tolerances or defaults.
- Preserve project history and provenance. Test loading older files when persistence changes.
- Use synthetic fixtures. Keep examinations, identifiers, private paths and model weights out of commits and PRs.
- Report which checks ran and distinguish simulated results from manual desktop or model testing. Leave merges to maintainers.
