# Dosya Yolu: REPO_ROOT/nova9.py
# Amac: Nova9 Runtime Bootstrap icin tek executable Python entrypoint saglamak
# Controller - Python
# Version: 1.10.6
# Aciklama: Composition root'u kurar, runtime host ve Local Control Plane server'i baslatir, tick loop calistirir ve SIGINT/SIGTERM ile graceful shutdown yapar.

# Bagimli Oldugu Katman: Controller

import argparse
import json
import signal
import threading

from tools.application_paths import default_config_directory


DEFAULT_CONFIG_DIRECTORY = default_config_directory()
ARG_CONFIG_DIRECTORY = "--config-dir"
ARG_ONCE = "--once"
ARG_CHECK_CONFIG = "--check-config"
EXIT_OK = 0
EXIT_STARTUP_FAILED = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nova10")
    parser.add_argument(
        ARG_CONFIG_DIRECTORY,
        default=DEFAULT_CONFIG_DIRECTORY,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(ARG_ONCE, action="store_true")
    mode.add_argument(ARG_CHECK_CONFIG, action="store_true")
    return parser


def emit(payload: dict) -> None:
    print(
        json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ),
        flush=True,
    )


def main() -> int:
    args = build_parser().parse_args()
    if args.check_config:
        try:
            from tools.runtime_preflight import check_configuration

            emit(check_configuration(args.config_dir))
            return EXIT_OK
        except Exception:
            emit({"application": "Nova10", "configuration": "INVALID",
                  "error": "NOVA10_CONFIG_CHECK_FAILED", "runtime": "NOT_STARTED"})
            return EXIT_STARTUP_FAILED

    try:
        from tools.runtime_preflight import check_configuration
        from tools.runtime_composition_root import RuntimeCompositionRoot

        check_configuration(args.config_dir)
        composition = RuntimeCompositionRoot().build(
            args.config_dir,
            observation_only=True,
        )
    except Exception:
        emit({"application": "Nova10", "state": "FAILED",
              "error": "NOVA10_RUNTIME_STARTUP_FAILED"})
        return EXIT_STARTUP_FAILED

    from views.runtime_host_view import RuntimeHostView

    stop_event = threading.Event()

    def request_stop(signum, frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_stop)

    try:
        started = composition.controller.start()
        composition.control_plane_server.start()
        emit(started)

        if args.once:
            emit(composition.controller.tick())
            composition.control_plane_server.stop()
            emit(composition.controller.stop())
            return EXIT_OK

        while not stop_event.wait(
            composition.idle_sleep_seconds
        ):
            composition.controller.tick()

        composition.control_plane_server.stop()
        emit(composition.controller.stop())
        return EXIT_OK
    except Exception:
        emit(
            RuntimeHostView().render_failure(
                "NOVA10_RUNTIME_LIFECYCLE_FAILED",
            )
        )
        try:
            composition.control_plane_server.stop()
        except Exception:
            pass
        try:
            emit(composition.controller.stop())
        except Exception:
            pass
        return EXIT_STARTUP_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
