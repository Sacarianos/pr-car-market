"""The notebook runs, and no notebook holds results from real ads. This repo is public."""

import gzip
import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_clean import database

from car_market.ad_page import parse_ad
from car_market.store import load_folder

ROOT = Path(__file__).parent.parent
NOTEBOOK = ROOT / "notebooks" / "market.ipynb"
CELL_KEYS = {"cell_type", "execution_count", "id", "metadata", "outputs", "source"}


def results(notebook: dict[str, Any]) -> list[str]:
    """Everything in a notebook that isn't its text and code."""
    found = [
        f"metadata: {key}" for key in notebook["metadata"].keys() - {"kernelspec", "language_info"}
    ]
    for number, cell in enumerate(notebook["cells"], start=1):
        found += [f"cell {number}: {key}" for key in cell.keys() - CELL_KEYS]
        found += [
            f"cell {number}: {key}"
            for key in ("execution_count", "metadata", "outputs")
            if cell.get(key)
        ]
    return found


def with_results() -> dict[str, Any]:
    notebook = json.loads(NOTEBOOK.read_text())
    notebook["metadata"]["widgets"] = {"state": "7875550101"}
    notebook["cells"][0]["attachments"] = {"ad.png": {"image/png": "aGk="}}
    notebook["cells"][1] |= {
        "execution_count": 1,
        "metadata": {"execution": {"iopub.execute_input": "2026-12-26"}},
        "outputs": [{"output_type": "stream", "name": "stdout", "text": ["7875550101"]}],
    }
    return notebook


def test_no_notebook_is_committed_with_its_results() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.ipynb"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    notebooks = [ROOT / name for name in listed.split("\0") if name]
    assert NOTEBOOK in notebooks
    held = {path.name: results(json.loads(path.read_text())) for path in notebooks if path.exists()}
    assert not any(held.values()), f"open it with `make notebook` and save it: {held}"


def test_results_are_found_wherever_a_notebook_keeps_them() -> None:
    assert sorted(results(with_results())) == [
        "cell 1: attachments",
        "cell 2: execution_count",
        "cell 2: metadata",
        "cell 2: outputs",
        "metadata: widgets",
    ]


def test_saving_in_jupyter_drops_the_results() -> None:
    config = SimpleNamespace(FileContentsManager=SimpleNamespace())
    runpy.run_path(
        str(ROOT / "notebooks" / "jupyter_config.py"), init_globals={"get_config": lambda: config}
    )
    model = {"type": "notebook", "content": with_results()}
    config.FileContentsManager.pre_save_hook(model=model, path="", contents_manager=None)
    assert model["content"] == json.loads(NOTEBOOK.read_text())


def run_notebook(folder: Path) -> str:
    """Run every cell the way Jupyter does, on `data/market.db` in the folder."""
    (folder / "notebooks").mkdir()
    shutil.copy(NOTEBOOK, folder / "notebooks")
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "nbconvert",
            "--to",
            "notebook",
            "--execute",
            "--stdout",
            str(folder / "notebooks" / NOTEBOOK.name),
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    outputs = [cell.get("outputs", []) for cell in json.loads(done.stdout)["cells"]]
    # Jupyter calls a cell done even when showing its last value failed.
    broken = [output for cell in outputs for output in cell if output["output_type"] == "error"]
    assert not broken, broken[0]["evalue"]
    return json.dumps(outputs)


def test_notebook_runs_on_a_database_built_from_the_fixtures(tmp_path: Path) -> None:
    pages = tmp_path / "data" / "pages"
    pages.mkdir(parents=True)
    for fixture in (ROOT / "tests" / "fixtures").glob("ad_*.html"):
        html = fixture.read_bytes()
        page = gzip.compress(html, mtime=1_780_000_000)
        (pages / f"{parse_ad(html).ad_id}.html.gz").write_bytes(page)
    loaded = load_folder(pages, tmp_path / "data" / "market.db")
    assert (loaded.new, loaded.failures) == (4, [])
    shown = run_notebook(tmp_path)
    assert "4 ads saved" in shown
    assert "Not enough used ads with a price yet." in shown


@pytest.mark.parametrize("ads", [0, 12])
def test_notebook_runs_with_no_ads_and_with_enough_to_compare(tmp_path: Path, ads: int) -> None:
    corolla = {"make_id": 49, "model_id": 717, "title": "Toyota Corolla LE", "year": 2022}
    made_up = [corolla | {"dealer_id": ad % 2 * 7, "price": 12_000 + 100 * ad} for ad in range(ads)]
    database(tmp_path / "data", *made_up)
    shown = run_notebook(tmp_path)
    assert f"{ads} ads saved" in shown
    assert shown.count("application/vnd.vegalite.v5+json") == (2 if ads else 0)
    assert ("$12,600" in shown) == bool(ads)  # The middle dealer price.
    assert ("$12,550" in shown) == bool(ads)  # The middle price of the LE, both sellers together.
    assert ("From 12 used ads" in shown) == bool(ads)
    assert ("no ads for Toyota Corolla" in shown) == (not ads)
