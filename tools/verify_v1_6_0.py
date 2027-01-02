# 📄 Dosya Yolu: /nova9/tools/verify_v1_6_0.py
# 📌 Amac: Nova9 v1.6 Universal Plugin Runtime invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.6.2
# Aciklama: Core lifecycle, atomic registry, reference adapter ve provider delivery-mode guvenlik kurallarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/plugin_runtime.yml",
    "services/plugin_contracts.py",
    "services/plugin_policy_service.py",
    "services/plugin_dependency_service.py",
    "services/plugin_lifecycle_service.py",
    "services/plugin_capability_service.py",
    "repositories/plugin_repository.py",
    "repositories/sqlite_plugin_repository.py",
    "tools/plugin_manifest_loader.py",
    "tools/plugin_package_adapter.py",
    "tools/plugin_sandbox_adapter.py",
    "tools/plugin_runtime_adapter.py",
    "tools/plugin_adapter_factory.py",
    "tools/semver_tool.py",
    "controllers/plugin_controller.py",
    "views/plugin_view.py",
    "language/plugin_tr.yml",
    "language/reference_plugin_tr.yml",
    "tools/plugin_config_resolver.py",
    "tools/http_json_transport.py",
    "tools/safe_git_tool.py",
    "tools/gitea_plugin_adapter.py",
    "tools/searxng_plugin_adapter.py",
    "tools/qdrant_plugin_adapter.py",
    "tools/git_plugin_adapter.py",
    "tools/reference_plugin_adapter_factory.py",
    "tools/plugin_worker_bridge_adapter.py",
    "tools/worker_proxy_plugin_adapter.py",
    "tools/worker_proxy_plugin_adapter_factory.py",
    "tools/composite_plugin_adapter_factory.py",
    "tools/reference_worker_local_adapter_factory.py",
    "config/plugins/gitea.yml",
    "config/plugins/searxng.yml",
    "config/plugins/qdrant.yml",
    "config/plugins/git.yml",
    "tools/smoke_v1_6_0.py",
    "tools/smoke_v1_6_reference_adapters.py",
)

EXPECTED_CONFIG = (
    "health_required_before_enable: true",
    "auto_rollback_on_failed_update: true",
    "preserve_previous_version: true",
    "require_sha256_package_digest: true",
)

EXPECTED_REPOSITORY = (
    "def install_plugin(",
    "def save_version_and_update_plugin(",
    "BEGIN IMMEDIATE",
)

EXPECTED_REFERENCE = (
    "PLUGIN_WORKER_PROXY_REQUIRED",
    "class GiteaPluginAdapter",
    "class SearxngPluginAdapter",
    "class QdrantPluginAdapter",
    "class GitPluginAdapter",
    "class WorkerProxyPluginAdapter",
)

EXPECTED_LIFECYCLE = (
    "def install(",
    "def configure(",
    "def enable(",
    "def update(",
    "def rollback(",
    "def disable(",
    "def uninstall(",
)

EXPECTED_MANIFEST_FRAGMENTS = {
    "config/plugins/gitea.yml": (
        "capability_id: gitea.issue.create",
        "delivery_mode: NON_IDEMPOTENT",
    ),
    "config/plugins/qdrant.yml": (
        "capability_id: qdrant.upsert",
        "delivery_mode: IDEMPOTENCY_KEY",
    ),
    "config/plugins/git.yml": (
        "runtime_mode: WORKER",
        "capability_id: git.commit",
        "delivery_mode: PROBE_REQUIRED",
    ),
}


def _missing_fragments(text: str, fragments: tuple[str, ...]) -> list[str]:
    return [item for item in fragments if item not in text]


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    missing = [path for path in REQUIRED_FILES if not (root / path).exists()]
    if missing:
        print("VERIFY_FAIL")
        for path in missing:
            print(path)
        return 1

    config = (root / "config/plugin_runtime.yml").read_text(encoding="utf-8")
    absent_config = _missing_fragments(config, EXPECTED_CONFIG)
    if absent_config:
        print("VERIFY_FAIL")
        for item in absent_config:
            print(item)
        return 2

    repository_text = (
        root / "repositories/sqlite_plugin_repository.py"
    ).read_text(encoding="utf-8")
    absent_repository = _missing_fragments(
        repository_text,
        EXPECTED_REPOSITORY,
    )
    if absent_repository:
        print("VERIFY_FAIL")
        for item in absent_repository:
            print(item)
        return 3

    lifecycle_text = (
        root / "services/plugin_lifecycle_service.py"
    ).read_text(encoding="utf-8")
    absent_lifecycle = _missing_fragments(
        lifecycle_text,
        EXPECTED_LIFECYCLE,
    )
    if absent_lifecycle:
        print("VERIFY_FAIL")
        for item in absent_lifecycle:
            print(item)
        return 4

    reference_text = "\n".join(
        (
            (
                root / "tools/reference_plugin_adapter_factory.py"
            ).read_text(encoding="utf-8"),
            (
                root / "tools/gitea_plugin_adapter.py"
            ).read_text(encoding="utf-8"),
            (
                root / "tools/searxng_plugin_adapter.py"
            ).read_text(encoding="utf-8"),
            (
                root / "tools/qdrant_plugin_adapter.py"
            ).read_text(encoding="utf-8"),
            (
                root / "tools/git_plugin_adapter.py"
            ).read_text(encoding="utf-8"),
            (
                root / "tools/worker_proxy_plugin_adapter.py"
            ).read_text(encoding="utf-8"),
        )
    )
    absent_reference = _missing_fragments(
        reference_text,
        EXPECTED_REFERENCE,
    )
    if absent_reference:
        print("VERIFY_FAIL")
        for item in absent_reference:
            print(item)
        return 5

    for path, fragments in EXPECTED_MANIFEST_FRAGMENTS.items():
        manifest_text = (root / path).read_text(encoding="utf-8")
        absent_manifest = _missing_fragments(
            manifest_text,
            fragments,
        )
        if absent_manifest:
            print("VERIFY_FAIL")
            print(path)
            for item in absent_manifest:
                print(item)
            return 6

    remote_factory_text = (
        root / "tools/reference_plugin_adapter_factory.py"
    ).read_text(encoding="utf-8")
    remote_guard = (
        "manifest.runtime_mode is PluginRuntimeMode.WORKER",
        "manifest.adapter_type == self.TYPE_GIT",
        "raise ValueError(self.ERROR_WORKER_PROXY_REQUIRED)",
    )
    absent_guard = _missing_fragments(
        remote_factory_text,
        remote_guard,
    )
    if absent_guard:
        print("VERIFY_FAIL")
        for item in absent_guard:
            print(item)
        return 7

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
