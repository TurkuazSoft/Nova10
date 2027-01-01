# Dosya Yolu: REPO_ROOT/nova9.py
# Amac: Nova10 kanonik CLI icin mevcut Python runtime girisi
# Modul - Python
# Version: 1.10.16
# Aciklama: Config kontrolu, gozlem lifecycle ve asama bazli hata raporu
# Bagimli Oldugu Katman: Controller

import argparse
import errno
import json
import os
import signal
import sqlite3
import sys
import threading
from contextlib import ExitStack

from tools.application_paths import default_config_directory, default_data_root
from tools.runtime_instance_lock import RuntimeInstanceBusyError, hold_runtime_instance


DEFAULT_CONFIG_DIRECTORY = default_config_directory()
ARG_CONFIG_DIRECTORY = "--config-dir"
ARG_ONCE = "--once"
ARG_CHECK_CONFIG = "--check-config"
ARG_NATIVE_HOST_OBSERVATION = "--native-host-observation"
WEBUI_ENABLE_ENV = "NOVA10_WEBUI_ENABLED"
WEBUI_MEMORY_GRANT_ENV = "NOVA10_WEBUI_MEMORY_GRANT"
WEBUI_TASK_GRANT_ENV = "NOVA10_WEBUI_TASK_GRANT"
WEBUI_SKILL_GRANT_ENV = "NOVA10_WEBUI_SKILL_GRANT"
WEBUI_MEMORY_STORAGE_ENV = "NOVA10_WEBUI_MEMORY_STORAGE"
EXIT_OK = 0
EXIT_STARTUP_FAILED = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nova10")
    parser.add_argument(ARG_CONFIG_DIRECTORY, default=DEFAULT_CONFIG_DIRECTORY)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(ARG_ONCE, action="store_true")
    mode.add_argument(ARG_CHECK_CONFIG, action="store_true")
    mode.add_argument("--portable-qa", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--portable-tray", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--portable-memory", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--portable-postgresql-setup", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--portable-postgresql-workspace", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        ARG_NATIVE_HOST_OBSERVATION, action="store_true", help=argparse.SUPPRESS
    )
    return parser


def emit(payload: dict) -> None:
    print(
        json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True),
        flush=True,
    )


def failure(stage: str, code: str, *, component: str | None = None,
            check_only: bool = False) -> None:
    payload = {"application": "Nova10", "stage": stage, "error": code}
    if component is not None:
        payload["component"] = component
    if check_only:
        payload.update(configuration="INVALID", runtime="NOT_STARTED")
    else:
        payload.update(state="FAILED")
    emit(payload)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.check_config and args.native_host_observation:
        parser.error("native host observation requires the runtime lifecycle")
    if args.portable_postgresql_workspace:
        if args.native_host_observation or args.config_dir != DEFAULT_CONFIG_DIRECTORY:
            failure("postgresql_workspace", "PG_LOCAL_WORKSPACE_REFUSED")
            return EXIT_STARTUP_FAILED
        try:
            from tools.postgresql_local_workspace import run_local_workspace
            result=run_local_workspace(source=sys.stdin,output=sys.stderr)
        except (Exception, KeyboardInterrupt):
            failure("postgresql_workspace", "PG_LOCAL_WORKSPACE_REFUSED")
            return EXIT_STARTUP_FAILED
        emit({"application":"Nova10","stage":"postgresql_workspace","result":result,
              "default_backend_changed":False,"migration_performed":False})
        return EXIT_OK
    if args.portable_postgresql_setup:
        if args.native_host_observation or args.config_dir != DEFAULT_CONFIG_DIRECTORY:
            failure("postgresql_setup", "PG_LOCAL_SETUP_REFUSED")
            return EXIT_STARTUP_FAILED
        try:
            from tools.postgresql_local_setup import run_local_setup
            result = run_local_setup(source=sys.stdin, output=sys.stderr)
        except (Exception, KeyboardInterrupt):
            failure("postgresql_setup", "PG_LOCAL_SETUP_REFUSED")
            return EXIT_STARTUP_FAILED
        emit({"application":"Nova10", "stage":"postgresql_setup", "result":result,
              "default_backend_changed":False,"migration_performed":False,
              "workspace_started":False})
        return EXIT_OK
    if args.portable_qa or args.portable_tray or args.portable_memory:
        from tools.portable_qa import configure_portable_environment

        if (sys.platform != "win32" or args.native_host_observation
                or args.config_dir != DEFAULT_CONFIG_DIRECTORY
                or not sys.stdin.isatty() or not sys.stderr.isatty()):
            failure("portable_qa", "NOVA10_PORTABLE_INTERACTIVE_REQUIRED")
            return EXIT_STARTUP_FAILED
        try:
            configure_portable_environment(os.environ)
        except (OSError, ValueError, RuntimeError):
            failure("portable_qa", "NOVA10_PORTABLE_STATE_INVALID")
            return EXIT_STARTUP_FAILED

    stop_event = threading.Event()
    native_worker_host = None
    if args.native_host_observation:
        from tools.native_host_lifetime import start_host_lifetime_watch
        from tools.bundled_worker_commands import NATIVE_WORKER_HOST_ENV

        native_worker_host = os.environ.get(NATIVE_WORKER_HOST_ENV)
        if not native_worker_host:
            failure("native_host", "NOVA10_NATIVE_WORKER_HOST_INVALID")
            return EXIT_STARTUP_FAILED
        try:
            start_host_lifetime_watch(stop_event, sys.stdin.fileno())
        except (OSError, ValueError, RuntimeError, AttributeError):
            failure("native_host", "NOVA10_NATIVE_HOST_PIPE_INVALID")
            return EXIT_STARTUP_FAILED
    try:
        from tools.runtime_preflight import ConfigurationCheckError, check_configuration
    except ImportError:
        failure("dependencies", "NOVA10_DEPENDENCY_IMPORT_FAILED",
                check_only=args.check_config)
        return EXIT_STARTUP_FAILED

    try:
        configuration = check_configuration(args.config_dir)
    except ConfigurationCheckError as exc:
        failure("configuration", exc.code, component=exc.component,
                check_only=args.check_config)
        return EXIT_STARTUP_FAILED
    except Exception:
        failure("configuration", "NOVA10_CONFIG_CHECK_FAILED",
                check_only=args.check_config)
        return EXIT_STARTUP_FAILED

    if args.check_config:
        emit(configuration)
        return EXIT_OK

    try:
        from tools.runtime_composition_root import RuntimeCompositionRoot
        from tools.operator_cli_composition_root import OperatorCliCompositionRoot
        from tools.runtime_readiness import verify_observation_ready
    except ImportError:
        failure("dependencies", "NOVA10_DEPENDENCY_IMPORT_FAILED")
        return EXIT_STARTUP_FAILED

    if stop_event.is_set():
        return EXIT_OK

    enable_webui = os.environ.get(WEBUI_ENABLE_ENV) == "1"
    webui_memory_grant = os.environ.get(WEBUI_MEMORY_GRANT_ENV)
    memory_storage_request = os.environ.get(WEBUI_MEMORY_STORAGE_ENV)
    webui_task_grant = os.environ.get(WEBUI_TASK_GRANT_ENV)
    webui_skill_grant=os.environ.get(WEBUI_SKILL_GRANT_ENV)
    if webui_skill_grant is not None and (not enable_webui or webui_task_grant is not None or webui_memory_grant is not None or args.portable_tray):
        failure("webui","NOVA10_WEBUI_SKILL_SCOPE_INVALID")
        return EXIT_STARTUP_FAILED
    if webui_task_grant is not None and (not enable_webui or webui_memory_grant is not None or args.portable_tray):
        failure("webui", "NOVA10_WEBUI_TASK_SCOPE_INVALID")
        return EXIT_STARTUP_FAILED
    if (memory_storage_request not in (None, "1")
            or (memory_storage_request == "1" and (not enable_webui or webui_memory_grant is None))):
        failure("webui", "NOVA10_WEBUI_MEMORY_STORAGE_REQUEST_INVALID")
        return EXIT_STARTUP_FAILED
    if webui_memory_grant is not None and not enable_webui:
        failure("webui", "NOVA10_WEBUI_MEMORY_REQUIRES_WEBUI")
        return EXIT_STARTUP_FAILED
    if enable_webui and (args.once or native_worker_host is not None
                         or not sys.stdin.isatty() or not sys.stderr.isatty()):
        failure("webui", "NOVA10_WEBUI_INTERACTIVE_REQUIRED")
        return EXIT_STARTUP_FAILED

    with ExitStack() as stack:
        try:
            stack.enter_context(hold_runtime_instance(default_data_root()))
        except RuntimeInstanceBusyError:
            failure("instance_lock", "NOVA10_INSTANCE_ALREADY_RUNNING")
            return EXIT_STARTUP_FAILED
        except (OSError, ValueError, RuntimeError):
            failure("instance_lock", "NOVA10_INSTANCE_LOCK_FAILED")
            return EXIT_STARTUP_FAILED
        if args.portable_memory:
            from tools.workspace_memory_handoff import confirm_portable_memory_storage
            if not confirm_portable_memory_storage(source=sys.stdin, output=sys.stderr):
                print("Hafıza deposu açılmadı; yerel Windows konsolu ve açık onay gerekli. "
                      "Normal kullanım için nova10.exe'yi açın.", file=sys.stderr, flush=True)
                return EXIT_OK
            # The sanitized portable environment is never itself consent.
            # Only this explicit native console path may request storage.
            webui_memory_grant, memory_storage_request = "enroll", "1"
        return run_observation(
            RuntimeCompositionRoot, OperatorCliCompositionRoot,
            verify_observation_ready, args.config_dir, args.once,
            stop_event=stop_event,
            native_worker_host=native_worker_host, enable_webui=enable_webui,
            webui_memory_grant=webui_memory_grant, webui_task_grant=webui_task_grant,
            webui_skill_grant=webui_skill_grant,
            workspace_memory_storage=memory_storage_request == "1",
            portable_qa=args.portable_qa or args.portable_tray or args.portable_memory,
            portable_memory=args.portable_memory,
            portable_tray=args.portable_tray,
        )


def run_observation(composition_root, operator_root, readiness_check,
                    config_directory: str, once: bool,
                    *, stop_event: threading.Event | None = None,
                    native_worker_host: str | None = None, enable_webui: bool = False,
                    webui_memory_grant: str | None = None,
                    webui_task_grant: str | None = None,
                    webui_skill_grant: str | None = None,
                    workspace_memory_storage: bool = False,
                    portable_qa: bool = False, portable_tray: bool = False, portable_memory: bool = False) -> int:
    if stop_event is None:
        stop_event = threading.Event()

    def request_stop(signum, frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_stop)

    if stop_event.is_set():
        return EXIT_OK

    try:
        # Keep existing non-native composition callers unchanged.
        native_options = (
            {} if native_worker_host is None else {"native_worker_host": native_worker_host}
        )
        if enable_webui:
            native_options["enable_webui"] = True
        if workspace_memory_storage:
            native_options["workspace_memory_storage"] = True
        if portable_qa:
            native_options["portable_ollama"] = True
        if portable_tray:
            if not portable_qa or webui_memory_grant is not None or webui_task_grant is not None or webui_skill_grant is not None or workspace_memory_storage:
                raise PermissionError("NOVA10_DESKTOP_HANDOFF_DENIED")
            native_options["desktop_handoff"] = True
        composition = composition_root().build(
            config_directory, observation_only=True, **native_options
        )
    except sqlite3.Error:
        failure("composition", "NOVA10_DATABASE_INITIALIZATION_FAILED")
        return EXIT_STARTUP_FAILED
    except PermissionError as exc:
        code = ("PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED"
                if str(exc) == "PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED"
                else "NOVA10_RUNTIME_STARTUP_FAILED")
        failure("composition", code)
        return EXIT_STARTUP_FAILED
    except Exception:
        failure("composition", "NOVA10_RUNTIME_STARTUP_FAILED")
        return EXIT_STARTUP_FAILED

    stage = "host_start"
    host_started = False
    failed = False
    tray = None
    try:
        if not stop_event.is_set():
            started = composition.controller.start()
            host_started = True
            stage = "control_plane_bind"
            host, port = composition.control_plane_server.start()
            stage = "control_plane_readiness"
            client = operator_root().build_client(
                config_directory, bound_address=(host, port)
            )
            readiness_check(client, started)
            emit({
                **started,
                "application": "Nova10",
                "stage": "control_plane_ready",
                "readiness": "OBSERVATION_READY",
                "control_plane": {"host": host, "port": port},
                "execution_enabled": False,
            })
            if enable_webui and portable_tray:
                stage = "desktop_tray"
                from tools.portable_qa import open_local_handoff
                from tools.windows_tray import WindowsTray, hide_owned_console
                def show_desktop():
                    if stop_event.is_set():
                        return False
                    url, one_use = composition.control_plane_server.issue_workspace_pairing()
                    return open_local_handoff(url, one_use)
                tray = WindowsTray(show_desktop, stop_event.set)
                tray.start()
                # The icon is registered before the console is hidden; do not
                # let browser startup or a QA console reader affect ownership.
                hide_owned_console()
                if not show_desktop():
                    print("NOVA10: Tarayiciyi sistem tepsisindeki Ac seceneginden tekrar acin.",
                          file=sys.stderr, flush=True)
                if not tray.mark_startup_complete():
                    print("NOVA10_TRAY_STARTUP_MARKER_UNAVAILABLE",file=sys.stderr,flush=True)
            elif enable_webui:
                stage = "webui_pairing"
                # No code in JSON stdout, command-line, URL, log or persistent store.
                if not sys.stdin.isatty() or not sys.stderr.isatty():
                    raise PermissionError("NOVA10_WEBUI_INTERACTIVE_REQUIRED")
                if webui_skill_grant is not None:
                    from tools.workspace_skill_handoff import parse_skill_grant,confirm_skill_grant
                    try:
                        grant=parse_skill_grant(webui_skill_grant)
                        url,code=composition.control_plane_server.issue_workspace_pairing(
                            skill_grant=grant,approve_skills=lambda exact:
                            confirm_skill_grant(exact,source=sys.stdin,output=sys.stderr) and not stop_event.is_set())
                    except (ValueError,PermissionError):
                        print("Beceri kapsamı verilmedi; normal yerel eşleme.",file=sys.stderr,flush=True)
                        url,code=composition.control_plane_server.issue_workspace_pairing()
                elif webui_task_grant is not None:
                    from tools.workspace_task_handoff import parse_task_grant, confirm_task_grant
                    try:
                        grant = parse_task_grant(webui_task_grant)
                        url, code = composition.control_plane_server.issue_workspace_pairing(
                            task_grant=grant, approve_tasks=lambda exact:
                            confirm_task_grant(exact,source=sys.stdin,output=sys.stderr) and not stop_event.is_set())
                    except (ValueError,PermissionError):
                        print("Motor görev izni verilmedi; normal yerel eşleme.",file=sys.stderr,flush=True)
                        url, code = composition.control_plane_server.issue_workspace_pairing()
                elif webui_memory_grant is None:
                    url, code = composition.control_plane_server.issue_workspace_pairing()
                else:
                    from tools.workspace_memory_handoff import (
                        confirm_memory_grant, prepare_memory_scope,
                    )

                    stage = "webui_memory_grant"
                    try:
                        request = prepare_memory_scope(
                            composition, webui_memory_grant, source=sys.stdin,
                            output=sys.stderr, is_stopping=stop_event.is_set)
                        url, code = composition.control_plane_server.issue_workspace_pairing(
                            memory_grant=request, approve_memory=lambda scope:
                            confirm_memory_grant(scope, source=sys.stdin, output=sys.stderr)
                            and not stop_event.is_set())
                    except PermissionError as exc:
                        safe_reason = {
                            "PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED": "Yerel Windows konsol hesabı gerekli.",
                            "PROJECT_MEMORY_ENROLLMENT_STORAGE_REQUIRED": "Hafıza depolaması açık değil.",
                            "PROJECT_MEMORY_ENROLLMENT_CONFLICT": "Mevcut veya iptal edilmiş kayıt korundu.",
                            "PROJECT_MEMORY_ENROLLMENT_CANCELLED": "Kalıcı hafıza kurulumu iptal edildi.",
                            "PROJECT_MEMORY_ENROLLMENT_DENIED": "Hesap veya proje doğrulaması başarısız.",
                        }.get(str(exc))
                        if safe_reason is not None:
                            print(safe_reason, file=sys.stderr, flush=True)
                        print("Hafıza izni verilmedi. Normal web eşleştirmesi kullanılacak.",
                              file=sys.stderr, flush=True)
                        url, code = composition.control_plane_server.issue_workspace_pairing()
                stage = "webui_pairing"
                if portable_memory:
                    from tools.portable_qa import open_local_handoff
                    if not open_local_handoff(url, code):
                        composition.control_plane_server.revoke_workspace_memory()
                        # Invalidate the unconsumed pairing; do not print its secret.
                        composition.control_plane_server.issue_workspace_pairing()
                        stop_event.set()
                        print("Tarayıcı açılamadı; hafıza izni iptal edildi.", file=sys.stderr, flush=True)
                    else:
                        print("NOVA10 yerel tarayıcı açıldı. Ctrl+C ile kapatın.",
                              file=sys.stderr, flush=True)
                    del code
                else:
                    print(f"NOVA10 WebUI: {url}\nTek kullanimlik esleme kodu: {code}",
                          file=sys.stderr, flush=True)
                    del code
                    if portable_qa:
                        from tools.portable_qa import open_local_browser
                        if not open_local_browser(url):
                            print("Tarayicida yukaridaki yerel adresi acin.",
                                  file=sys.stderr, flush=True)
            stage = "runtime_tick"
            if once:
                emit(composition.controller.tick())
            else:
                while not stop_event.wait(composition.idle_sleep_seconds):
                    composition.controller.tick()
    except OSError as exc:
        failed = True
        code = "NOVA10_RUNTIME_LIFECYCLE_FAILED"
        if stage == "control_plane_bind":
            if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
                code = "NOVA10_CONTROL_PLANE_PORT_IN_USE"
            else:
                code = "NOVA10_CONTROL_PLANE_BIND_FAILED"
        elif stage == "control_plane_readiness":
            code = "NOVA10_CONTROL_PLANE_NOT_READY"
        elif stage == "desktop_tray":
            code = "NOVA10_TRAY_UNAVAILABLE"
        failure(stage, code)
    except Exception:
        failed = True
        code = (
            "NOVA10_CONTROL_PLANE_NOT_READY"
            if stage == "control_plane_readiness"
            else "NOVA10_TRAY_UNAVAILABLE" if stage == "desktop_tray"
            else "NOVA10_RUNTIME_LIFECYCLE_FAILED"
        )
        failure(stage, code)
    finally:
        if tray is not None:
            try:
                tray.close()
            except Exception:
                failed = True
                failure("desktop_tray_stop", "NOVA10_TRAY_STOP_FAILED")
        try:
            composition.control_plane_server.stop()
        except Exception:
            failed = True
            failure("control_plane_stop", "NOVA10_CONTROL_PLANE_STOP_FAILED")
        if host_started:
            try:
                stopped = composition.controller.stop()
                if not failed:
                    emit(stopped)
            except Exception:
                failed = True
                failure("host_stop", "NOVA10_HOST_STOP_FAILED")

    return EXIT_STARTUP_FAILED if failed else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
