# 📄 Dosya Yolu: /nova9/tools/safe_git_tool.py
# 📌 Amac: Git reference adapter icin raw shell olmadan sinirli Git islemleri saglamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Sabit argument listeleri ile status, head, commit ve idempotency probe islemlerini uygular.

# Bagimli Oldugu Katman: Tool

import subprocess
from pathlib import Path


class SafeGitTool:
    ERROR_REPOSITORY = "GIT_REPOSITORY_INVALID"
    ERROR_COMMAND = "GIT_COMMAND_FAILED"
    IDEMPOTENCY_TRAILER = "Nova9-Idempotency-Key"

    def status(self, repository_path: str) -> str:
        return self._run(
            repository_path,
            ["status", "--porcelain=v1"],
        )

    def head(self, repository_path: str) -> str:
        return self._run(
            repository_path,
            ["rev-parse", "HEAD"],
        ).strip()

    def commit_all(
        self,
        repository_path: str,
        message: str,
        idempotency_key: str,
        author_name: str,
        author_email: str,
    ) -> str:
        self._run(repository_path, ["add", "-A"])
        commit_message = (
            message.rstrip()
            + "\n\n"
            + self.IDEMPOTENCY_TRAILER
            + ": "
            + idempotency_key
        )
        self._run(
            repository_path,
            [
                "-c",
                "user.name=" + author_name,
                "-c",
                "user.email=" + author_email,
                "commit",
                "-m",
                commit_message,
            ],
        )
        return self.head(repository_path)

    def find_commit_by_idempotency_key(
        self,
        repository_path: str,
        idempotency_key: str,
    ) -> str | None:
        pattern = self.IDEMPOTENCY_TRAILER + ": " + idempotency_key
        output = self._run(
            repository_path,
            [
                "log",
                "--all",
                "--fixed-strings",
                "--grep=" + pattern,
                "--format=%H",
                "-n",
                "1",
            ],
        ).strip()
        return output or None

    def _run(
        self,
        repository_path: str,
        arguments: list[str],
    ) -> str:
        path = Path(repository_path)
        if not path.exists() or not path.is_dir():
            raise ValueError(self.ERROR_REPOSITORY)

        process = subprocess.run(
            ["git", "-C", str(path), *arguments],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if process.returncode != 0:
            raise RuntimeError(
                self.ERROR_COMMAND + ":" + process.stderr.strip()
            )
        return process.stdout
