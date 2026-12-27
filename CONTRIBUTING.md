# Contributing to EasyqMR

Start from an updated integration branch. For example, to fix echo ordering:

```sh
git fetch origin
git switch -c fix/echo-order origin/dev
uv sync --locked --extra dev
```

Run these checks from the repository root:

```sh
uv lock --check
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv run --no-sync python -m pytest -q
```

For a focused check, append a path such as `tests/test_t2.py` to the pytest command.
Use synthetic images for reproduction steps. Review screenshots and logs for identifiers.

Keep commits focused and use Conventional Commits such as `fix: preserve echo order`.
Open a pull request against `dev` and describe the validation and compatibility impact.
After review and passing checks, maintainers squash feature PRs into `dev`.
Release PRs go from `dev` to `main` using a merge commit to preserve ancestry.
