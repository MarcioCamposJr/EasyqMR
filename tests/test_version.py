import tomllib
from pathlib import Path

from easyqmr import __version__


def test_report_version_matches_package():
    metadata = Path(__file__).parents[1] / "pyproject.toml"
    with metadata.open("rb") as file:
        assert tomllib.load(file)["project"]["version"] == __version__
