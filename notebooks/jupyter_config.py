"""Save notebooks without their results, because this repo is public. `make notebook` uses this."""

from typing import Any

c: Any = get_config()  # type: ignore[name-defined]  # noqa: F821  # Jupyter provides it.


def drop_results(model: dict[str, Any], **_: Any) -> None:
    if model["type"] != "notebook":
        return
    notebook = model["content"]
    notebook["metadata"] = {
        "kernelspec": {
            "display_name": "Python 3 (ipykernel)",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python"},
    }
    for cell in notebook["cells"]:
        cell["metadata"] = {}
        cell.pop("attachments", None)
        if cell["cell_type"] == "code":
            cell["outputs"] = []
            cell["execution_count"] = None


c.FileContentsManager.pre_save_hook = drop_results
