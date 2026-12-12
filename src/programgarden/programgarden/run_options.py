"""Run options the open-source build does not have. They are refused, never ignored: ignoring
a request for a run without orders would turn it into a run that places real orders."""
import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path

_DRY_RUN = "Dry run is not part of the open-source build. The request was refused and nothing was run."
_DEEP = "Deep validation runs on the ProgramGarden platform only."


class RunOptionRefused(NotImplementedError):
    """A run asked for something this build does not do."""


def refuse_unsupported(params):
    if not isinstance(params, Mapping):
        return
    for key, value in list(params.items()):
        name = "".join(c for c in str(key).lower() if c.isalnum())
        if name.startswith("deepvalid") and value:
            raise RunOptionRefused(_DEEP)
        if name.startswith("dryrun") and (value or name != "dryrun"):
            raise RunOptionRefused(_DRY_RUN)


def refuse_before_order(context):
    """Right before a request leaves for the broker: the options as they are now."""
    params = getattr(context, "context_params", None)
    if params is not None and not isinstance(params, Mapping):
        raise RunOptionRefused("Run options are unreadable. No order was sent.")
    refuse_unsupported(params)


def refuse_stored(executor, definition, storage_dir, execution_key, job_id=None):
    """Refuse a stored run that asked for such an option, reading its database without writing.

    ``job_id`` set: that checkpoint only. Unset: every checkpoint of the execution."""
    from programgarden.database.db_naming import engine_db_filename
    resolved, validation = executor.compile(definition, None)
    if not validation.is_valid:
        return
    name = engine_db_filename(workflow_id=resolved.workflow_id, job_id=job_id or "", execution_key=execution_key)
    folders = [Path(storage_dir)] if storage_dir else [Path("/app/data"), Path("./app/data")]
    for path in (folder / name for folder in folders):
        if not path.is_file():
            continue
        try:
            wal = path.with_name(path.name + "-wal")
            # no pending log: read the file itself, which creates no side files
            mode = "mode=ro" if wal.is_file() and wal.stat().st_size else "mode=ro&immutable=1"
            conn = sqlite3.connect(f"{path.resolve().as_uri()}?{mode}", uri=True)
            try:
                if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'checkpoint_meta'").fetchone():
                    continue
                rows = conn.execute("SELECT job_id, context_params FROM checkpoint_meta").fetchall()
            finally:
                conn.close()
            stored = [json.loads(text) for job, text in rows if text and job_id in (None, job)]
        except (sqlite3.Error, ValueError) as exc:
            raise RunOptionRefused("The stored run options are unreadable. Nothing was run.") from exc
        for params in stored:
            refuse_unsupported(params)
