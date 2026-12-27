# Releasing EasyqMR

1. On a branch from dev, set the same release version in pyproject.toml and src/easyqmr/__init__.py. Run `uv lock` and inspect the diff.
2. Move Unreleased entries into a dated changelog section. Confirm authorship in CITATION.cff and record the version and release date there.
3. Run `uv sync --locked --extra dev`, `uv run --no-sync python -m pytest -q` and `uv build`. Check the packaged CLI and desktop with synthetic inputs.
4. After integration into dev, review a release PR from dev to main. Tag the approved merge commit with the version prefixed by v and publish the changelog excerpt.
5. Advance dev to the next development version and refresh the lockfile. Keep the citation tied to the published release.
