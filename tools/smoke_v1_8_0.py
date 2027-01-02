# 📄 Dosya Yolu: /nova9/tools/smoke_v1_8_0.py
# 📌 Amac: Runtime Bootstrap config, composition root, SQLite schema, host lifecycle, process identity ve inventory akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Gecici full runtime config/database ile gercek composition root kurar; presence config, local process adapter lifecycle ve inventory davranisini dogrular.

# Bagimli Oldugu Katman: Tool

from contextlib import closing
import json
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from services.bootstrap_contracts import RuntimeHostState
from tools.host_resource_inventory_adapter import (
    HostResourceInventoryAdapter,
)
from tools.local_process_adapter import LocalProcessAdapter
from tools.runtime_composition_root import RuntimeCompositionRoot
from tools.system_clock import SystemClock


CONFIG_FILES = (
    "goal_registry.yml",
    "action_ledger.yml",
    "runtime_supervisor.yml",
    "resource_scheduler.yml",
    "bootstrap.yml",
    "worker_runtime.yml",
    "control_plane.yml",
    "goal_dispatch.yml",
    "goal_admission.yml",
    "goal_execution_plan.yml",
    "semantic_milestone.yml",
    "presence.yml",
    "driver_providers.yml",
    "biometric.yml",
    "virtual_display.yml",
    "secret_store.yml",
)

EXPECTED_TABLES = frozenset(
    {
        "principals",
        "principal_presence",
        "goal_authority_envelopes",
        "goals",
        "goal_checkpoints",
        "goal_events",
        "goal_assignments",
        "goal_execution_plans",
        "goal_execution_plan_steps",
        "semantic_milestones",
        "semantic_milestone_dependencies",
        "semantic_milestone_verifications",
        "action_ledger",
        "runtime_workers",
        "runtime_resource_leases",
        "runtime_resource_lease_devices",
        "scheduler_requests",
        "plugin_registry",
        "plugin_versions",
    }
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    with TemporaryDirectory() as directory:
        temp_root = Path(directory)
        config_root = temp_root / "config"
        config_root.mkdir(parents=True, exist_ok=True)
        database_path = temp_root / "runtime.db"

        for name in CONFIG_FILES:
            source = (root / "config" / name).read_text(
                encoding="utf-8"
            )
            source = source.replace(
                "data/nova9_goal_registry.db",
                database_path.as_posix(),
            )
            (config_root / name).write_text(
                source,
                encoding="utf-8",
            )

        composition = RuntimeCompositionRoot().build(
            str(config_root)
        )
        assert composition.idle_sleep_seconds > 0

        started = composition.controller.start()
        assert started["state"] == RuntimeHostState.RUNNING.value

        health = composition.services.runtime_health.build_graph()
        assert health.captured_at is not None
        assert health.nodes

        composition.controller.tick()
        stopped = composition.controller.stop()
        assert stopped["state"] == RuntimeHostState.STOPPED.value

        with closing(sqlite3.connect(database_path)) as connection, connection:
            tables = {
                row[0]
                for row in connection.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                    """
                ).fetchall()
            }
        assert EXPECTED_TABLES.issubset(tables)

        launcher_ref = "NOVA9_SMOKE_WORKER"
        command = json.dumps(
            [
                sys.executable,
                "-c",
                "import time; time.sleep(30)",
            ],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        os.environ[launcher_ref] = command
        try:
            process_adapter = LocalProcessAdapter(
                {"smoke": launcher_ref}
            )
            launch = process_adapter.launch(
                "smoke",
                "smoke-worker",
                (),
                None,
            )
            status = process_adapter.status(
                launch.pid,
                launch.process_token,
            )
            assert status.running

            process_adapter.terminate(
                launch.pid,
                launch.process_token,
                2,
            )
            status = process_adapter.status(
                launch.pid,
                launch.process_token,
            )
            assert not status.running
        finally:
            os.environ.pop(launcher_ref, None)

        resources = HostResourceInventoryAdapter(
            SystemClock()
        ).capture()
        assert resources.logical_cpu_count > 0
        assert resources.total_memory_mb > 0
        assert resources.available_memory_mb >= 0

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
