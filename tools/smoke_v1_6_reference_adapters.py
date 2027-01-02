# 📄 Dosya Yolu: /nova9/tools/smoke_v1_6_reference_adapters.py
# 📌 Amac: Gitea, SearXNG, Qdrant ve Git referans adapter zincirlerini smoke test etmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Fake HTTP, config, Git ve worker bridge ile remote adapter ve worker proxy davranislarini dogrular.

# Bagimli Oldugu Katman: Tool

import json
from pathlib import Path

from services.action_contracts import (
    DeliveryMode,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import (
    PluginHealthStatus,
    PluginRuntimeMode,
)
from services.plugin_policy_service import PluginPolicyService
from tools.composite_plugin_adapter_factory import CompositePluginAdapterFactory
from tools.http_json_transport import HttpJsonResponse
from tools.plugin_config_resolver import PluginConfigResolver
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.plugin_worker_bridge_adapter import PluginWorkerBridgeAdapter
from tools.reference_plugin_adapter_factory import ReferencePluginAdapterFactory
from tools.reference_worker_local_adapter_factory import (
    ReferenceWorkerLocalAdapterFactory,
)
from tools.semver_tool import SemverTool
from tools.worker_proxy_plugin_adapter_factory import (
    WorkerProxyPluginAdapterFactory,
)


class FakeConfigResolver(PluginConfigResolver):
    def __init__(self) -> None:
        self._configs = {
            "ref:gitea": {
                "base_url": "https://gitea.local",
                "token": "token",
                "owner": "owner",
                "repo": "repo",
            },
            "ref:searxng": {
                "base_url": "https://searx.local",
            },
            "ref:qdrant": {
                "base_url": "https://qdrant.local",
                "collection": "docs",
                "api_key": "key",
            },
            "ref:git": {
                "repository_path": "/fake/repo",
                "author_name": "Nova9",
                "author_email": "nova9@example.invalid",
            },
        }

    def resolve(self, config_ref: str):
        return self._configs[config_ref]


class FakeHttpTransport:
    def __init__(self) -> None:
        self.gitea_issues: list[dict] = []

    def request(
        self,
        method: str,
        url: str,
        headers=None,
        query=None,
        body_json=None,
    ) -> HttpJsonResponse:
        if url.startswith("https://gitea.local"):
            if url.endswith("/issues") and method == "POST":
                issue = {
                    "number": len(self.gitea_issues) + 1,
                    "title": body_json["title"],
                    "body": body_json["body"],
                }
                self.gitea_issues.append(issue)
                return self._response(201, issue)
            if url.endswith("/issues") and method == "GET":
                return self._response(200, list(self.gitea_issues))
            return self._response(200, {"name": "repo"})

        if url.startswith("https://searx.local"):
            return self._response(
                200,
                {
                    "query": (query or {}).get("q"),
                    "results": [{"title": "result"}],
                },
            )

        if url.startswith("https://qdrant.local"):
            if url.endswith("/points/query"):
                return self._response(
                    200,
                    {"result": {"points": []}},
                )
            if url.endswith("/points") and method == "PUT":
                return self._response(
                    200,
                    {"status": "ok"},
                )
            return self._response(
                200,
                {"result": {"status": "green"}},
            )

        return self._response(404, {"error": "not-found"})

    @staticmethod
    def _response(status_code: int, body_json) -> HttpJsonResponse:
        return HttpJsonResponse(
            status_code=status_code,
            body_json=body_json,
            body_text=json.dumps(body_json),
        )


class FakeGitTool:
    def __init__(self) -> None:
        self.head_sha = "a" * 40
        self.commits: dict[str, str] = {}

    def status(self, repository_path: str) -> str:
        return " M README.md"

    def head(self, repository_path: str) -> str:
        return self.head_sha

    def commit_all(
        self,
        repository_path: str,
        message: str,
        idempotency_key: str,
        author_name: str,
        author_email: str,
    ) -> str:
        sha = self.commits.get(idempotency_key)
        if sha is None:
            sha = format(len(self.commits) + 1, "040x")
            self.commits[idempotency_key] = sha
            self.head_sha = sha
        return sha

    def find_commit_by_idempotency_key(
        self,
        repository_path: str,
        idempotency_key: str,
    ) -> str | None:
        return self.commits.get(idempotency_key)


class FakeWorkerBridge(PluginWorkerBridgeAdapter):
    def __init__(self) -> None:
        self._workers = {}

    def register(self, worker_id: str, adapter) -> None:
        self._workers[worker_id] = adapter

    def execute(
        self,
        worker_id: str,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ):
        return self._workers[worker_id].execute(
            operation,
            payload_json,
            idempotency_key,
        )

    def probe(
        self,
        worker_id: str,
        operation: str,
        idempotency_key: str,
    ):
        return self._workers[worker_id].probe(
            operation,
            idempotency_key,
        )

    def health(self, worker_id: str):
        return self._workers[worker_id].health()


def load_manifest(name: str):
    root = Path(__file__).resolve().parents[1]
    text = (
        root / "config" / "plugins" / (name + ".yml")
    ).read_text(encoding="utf-8")
    return PluginManifestLoader().load(text)


def assert_policy(manifest) -> None:
    policy = PluginPolicyService(
        supported_api_versions=frozenset({"1"}),
        sandbox_profiles={
            "network_service": frozenset({"network.outbound"}),
            "vector_service": frozenset({"network.outbound"}),
            "local_vcs": frozenset(
                {
                    "filesystem.read",
                    "filesystem.write",
                    "process.spawn",
                }
            ),
        },
        risk_level_min=0,
        risk_level_max=10,
        semver_tool=SemverTool(),
    )
    result = policy.validate(manifest)
    assert result.allowed, result.reason_codes


def main() -> int:
    resolver = FakeConfigResolver()
    http = FakeHttpTransport()
    git_tool = FakeGitTool()

    gitea_manifest = load_manifest("gitea")
    searxng_manifest = load_manifest("searxng")
    qdrant_manifest = load_manifest("qdrant")
    git_manifest = load_manifest("git")

    for manifest in (
        gitea_manifest,
        searxng_manifest,
        qdrant_manifest,
        git_manifest,
    ):
        assert_policy(manifest)

    gitea_create = next(
        item
        for item in gitea_manifest.capabilities
        if item.capability_id == "gitea.issue.create"
    )
    assert gitea_create.delivery_mode is DeliveryMode.NON_IDEMPOTENT

    qdrant_upsert = next(
        item
        for item in qdrant_manifest.capabilities
        if item.capability_id == "qdrant.upsert"
    )
    assert qdrant_upsert.delivery_mode is DeliveryMode.IDEMPOTENCY_KEY
    assert git_manifest.runtime_mode is PluginRuntimeMode.WORKER

    remote_factory = ReferencePluginAdapterFactory(
        resolver,
        http,
    )

    gitea = remote_factory.build(
        gitea_manifest,
        "ref:gitea",
        "sandbox:gitea",
    )
    assert gitea.health().status is PluginHealthStatus.HEALTHY
    created = gitea.execute(
        "gitea.issue.create",
        '{"title":"Test","body":"Body"}',
        "idem-gitea-1",
    )
    assert created.outcome is ExecutionOutcome.APPLIED
    probed = gitea.probe(
        "gitea.issue.create",
        "idem-gitea-1",
    )
    assert probed.outcome is ProbeOutcome.APPLIED

    searxng = remote_factory.build(
        searxng_manifest,
        "ref:searxng",
        "sandbox:searxng",
    )
    search = searxng.execute(
        "searxng.search",
        '{"q":"Nova9"}',
        "read-only",
    )
    assert search.outcome is ExecutionOutcome.APPLIED

    qdrant = remote_factory.build(
        qdrant_manifest,
        "ref:qdrant",
        "sandbox:qdrant",
    )
    assert qdrant.health().status is PluginHealthStatus.HEALTHY
    upsert = qdrant.execute(
        "qdrant.upsert",
        '{"points":[{"id":"point-1","vector":[0.1,0.2]}]}',
        "idem-qdrant-1",
    )
    assert upsert.outcome is ExecutionOutcome.APPLIED
    query = qdrant.execute(
        "qdrant.query",
        '{"query":[0.1,0.2],"limit":3}',
        "read-only",
    )
    assert query.outcome is ExecutionOutcome.APPLIED

    worker_local_factory = ReferenceWorkerLocalAdapterFactory(
        resolver,
        git_tool,
    )
    local_git = worker_local_factory.build(
        git_manifest,
        "ref:git",
        "sandbox:git",
    )

    bridge = FakeWorkerBridge()
    git_worker_id = (
        "plugin:"
        + git_manifest.plugin_id
        + ":"
        + git_manifest.version
    )
    bridge.register(git_worker_id, local_git)

    composite = CompositePluginAdapterFactory(
        remote_factory=remote_factory,
        worker_factory=WorkerProxyPluginAdapterFactory(bridge),
    )
    git_proxy = composite.build(
        git_manifest,
        "ref:git",
        "sandbox:git",
    )
    assert git_proxy.health().status is PluginHealthStatus.HEALTHY
    committed = git_proxy.execute(
        "git.commit",
        '{"message":"Nova9 test commit"}',
        "idem-git-1",
    )
    assert committed.outcome is ExecutionOutcome.APPLIED
    git_probe = git_proxy.probe(
        "git.commit",
        "idem-git-1",
    )
    assert git_probe.outcome is ProbeOutcome.APPLIED
    assert git_probe.external_reference == committed.external_reference

    print("REFERENCE_SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
