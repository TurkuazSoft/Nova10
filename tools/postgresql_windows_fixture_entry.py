# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_fixture_entry.py
# Amac: Sabit Windows PG fixture icin pipe'siz sonuc ve kapali hata kaydi.
# Modul - Python QA | BURAK DEV STANDARD
"""Only fixed synthetic child launched by the wrapper's Windows Job Object."""
import contextlib
import os
from pathlib import Path
import sys

from tools.postgresql_qa_diagnostics import safe_child_codes


def main():
    if (os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GITHUB_REPOSITORY") != "TurkuazSoft/Nova10"
            or os.environ.get("NOVA10_PG_FIXED_QA") != "synthetic-only"):
        return 1
    base=Path.cwd().resolve(strict=True)
    if Path(os.environ["NOVA10_PG_FIXTURE_ROOT"]).resolve(strict=True)!=base/"cluster-fixture":
        return 1
    result=base/"native-result.json"
    error=base/"native-error.txt"
    try:
        from tools.portable_postgresql_driver import load_windows_driver, require_loaded_driver
        from tools.portable_postgresql import PortablePostgreSQLError
        before=(os.environ.get("PATH"),os.environ.get("PSYCOPG_IMPL"))
        module=load_windows_driver(base/"app-root")
        if module is not load_windows_driver(base/"app-root") or before!=(
                os.environ.get("PATH"),os.environ.get("PSYCOPG_IMPL")):
            raise RuntimeError("PG_QA_DRIVER_LOADER_REUSE")
        try:
            require_loaded_driver(base/"unowned-runtime")
        except PortablePostgreSQLError:
            pass
        else:
            raise RuntimeError("PG_QA_DRIVER_LOADER_REUSE")
        from tools.verify_postgresql_owner_boundary import main as fixture
        with result.open("x",encoding="utf-8") as output, contextlib.redirect_stdout(output):
            fixture()
        return 0
    except Exception as exc:
        # No SQL, paths, password or raw traceback. Known fixed exceptions only.
        if isinstance(exc, RuntimeError):
            codes=safe_child_codes("RuntimeError: "+str(exc))
        else:
            codes=("PG_QA_NATIVE_UNCLASSIFIED",)
        with error.open("x",encoding="ascii") as out:
            out.write(",".join(codes))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
