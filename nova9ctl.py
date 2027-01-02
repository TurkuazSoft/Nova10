# Dosya Yolu: REPO_ROOT/nova9ctl.py
# Amac: Nova9 Operator CLI icin executable komut satiri entrypoint'ini saglamak
# Controller - Python
# Version: 1.27.0
# Aciklama: Runtime, driver/provider availability, authority-safe goal-create, execution plan, action/assignment/milestone/completion observability ve durable milestone mutation argumanlarini typed request'e cevirir.

# Bagimli Oldugu Katman: Controller

import argparse
import json
import sys

from services.goal_contracts import GoalState
from services.goal_control_contracts import (
    OPERATOR_GOAL_TARGET_STATES,
)
from services.operator_cli_contracts import (
    OperatorCliCommand,
    OperatorCliRequest,
)
from tools.application_paths import default_config_directory
from tools.operator_cli_composition_root import (
    OperatorCliCompositionRoot,
)
from views.operator_cli_view import OperatorCliView


PROGRAM_NAME = "nova10"
DEFAULT_CONFIG_DIRECTORY = default_config_directory()

ARG_CONFIG_DIRECTORY = "--config-dir"
ARG_REQUEST_ID = "--request-id"
ARG_PRINCIPAL_ID = "--principal-id"
ARG_TITLE = "--title"
ARG_CAPABILITY = "--capability"
ARG_RESOURCE = "--resource"
ARG_RISK_CEILING = "--risk-ceiling"
ARG_PLAN_STEP = "--step"
ARG_PAYLOAD_JSON = "--payload-json"

DEST_COMMAND = "command"
DEST_IDENTIFIER = "identifier"
DEST_TARGET_STATE = "target_state"
DEST_REQUEST_ID = "request_id"
DEST_PRINCIPAL_ID = "principal_id"
DEST_TITLE = "title"
DEST_CAPABILITIES = "capabilities"
DEST_RESOURCES = "resources"
DEST_RISK_CEILING = "risk_ceiling"
DEST_PLAN_STEPS = "plan_steps"
DEST_PAYLOAD_JSON = "payload_json"

EXIT_OK = 0
EXIT_FAILED = 1

ERROR_UNKNOWN = "OPERATOR_CLI_UNKNOWN_ERROR"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME
    )
    parser.add_argument(
        ARG_CONFIG_DIRECTORY,
        default=DEFAULT_CONFIG_DIRECTORY,
    )
    parser.add_argument(
        ARG_REQUEST_ID,
        dest=DEST_REQUEST_ID,
        default=None,
    )
    parser.add_argument(
        ARG_PRINCIPAL_ID,
        dest=DEST_PRINCIPAL_ID,
        default=None,
    )
    parser.add_argument(
        ARG_TITLE,
        dest=DEST_TITLE,
        default=None,
    )
    parser.add_argument(
        ARG_CAPABILITY,
        dest=DEST_CAPABILITIES,
        action="append",
        default=None,
    )
    parser.add_argument(
        ARG_RESOURCE,
        dest=DEST_RESOURCES,
        action="append",
        default=None,
    )
    parser.add_argument(
        ARG_RISK_CEILING,
        dest=DEST_RISK_CEILING,
        type=int,
        default=None,
    )
    parser.add_argument(
        ARG_PLAN_STEP,
        dest=DEST_PLAN_STEPS,
        action="append",
        default=None,
    )
    parser.add_argument(
        ARG_PAYLOAD_JSON,
        dest=DEST_PAYLOAD_JSON,
        default=None,
    )
    parser.add_argument(
        DEST_COMMAND,
        choices=[
            command.value
            for command in OperatorCliCommand
        ],
    )
    parser.add_argument(
        DEST_IDENTIFIER,
        nargs="?",
        default=None,
    )
    parser.add_argument(
        DEST_TARGET_STATE,
        nargs="?",
        default=None,
        choices=[
            state.value
            for state in OPERATOR_GOAL_TARGET_STATES
        ],
    )
    return parser


def build_request(
    args: argparse.Namespace,
) -> OperatorCliRequest:
    return OperatorCliRequest(
        command=OperatorCliCommand(
            args.command
        ),
        identifier=args.identifier,
        target_state=(
            GoalState(args.target_state)
            if args.target_state is not None
            else None
        ),
        request_id=args.request_id,
        principal_id=args.principal_id,
        title=args.title,
        capability_set=(
            frozenset(args.capabilities)
            if args.capabilities is not None
            else None
        ),
        resource_scope=(
            frozenset(args.resources)
            if args.resources is not None
            else None
        ),
        risk_ceiling=args.risk_ceiling,
        plan_steps=(
            tuple(args.plan_steps)
            if args.plan_steps is not None
            else None
        ),
        payload_json=args.payload_json,
    )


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
    if len(sys.argv) == 3 and sys.argv[1] == "--export-authority-snapshot":
        try:
            from tools.authority_snapshot_export import export_snapshot

            sys.stdout.buffer.write(export_snapshot(sys.argv[2]))
            sys.stdout.buffer.flush()
            return EXIT_OK
        except Exception:
            return EXIT_FAILED
    args = build_parser().parse_args()
    view = OperatorCliView()

    try:
        composition = (
            OperatorCliCompositionRoot().build(
                args.config_dir
            )
        )
        result = composition.controller.execute(
            build_request(args)
        )
    except Exception as exc:
        emit(
            view.render_failure(
                str(exc) or ERROR_UNKNOWN
            )
        )
        return EXIT_FAILED

    emit(result)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
