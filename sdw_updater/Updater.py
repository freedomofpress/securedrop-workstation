"""
Utility library for checking and applying SecureDrop Workstation VM updates.

This library is meant to be called by the SecureDrop launcher, which
is opened by the user when clicking on the desktop, opening
/usr/bin/sdw-updater.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable, Collection
from datetime import datetime, timedelta
from enum import Enum
from typing import IO, Any, TypeGuard

from sdw_util import Util
from securedrop_manage.products import get_installed_product, get_provisioned_product

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
DEFAULT_HOME = ".securedrop_updater"
FLAG_FILE_STATUS_DOM0 = os.path.join(DEFAULT_HOME, "sdw-update-status")
FLAG_FILE_LAST_UPDATED_DOM0 = os.path.join(DEFAULT_HOME, "sdw-last-updated")
LOCK_FILE = "sdw-updater.lock"
LOG_FILE = "updater.log"
DETAIL_LOG_FILE = "updater-detail.log"
DETAIL_LOGGER_PREFIX = "detail"  # For detailed logs such as Salt states

SD_UPDATER_TAG = "sd-updater"  # We update all templates with this tag

# We use a hardcoded temporary directory path in dom0. As dom0 is not
# a multi-user environment, we can safely assume that only the Updater is
# managing that filepath. Later on, we should consider porting the check-migration
# logic to leverage the Qubes Python API.
MIGRATION_DIR = "/tmp/sdw-migrations"

sdlog = Util.get_logger(module=__name__)
detail_log = Util.get_logger(prefix=DETAIL_LOGGER_PREFIX, module=__name__)


# sys-* VMs that we manage updates for, but aren't tagged with sd-workstation
SYSTEM_VMS = ("sys-net", "sys-firewall", "sys-usb")


def _get_current_templates() -> set[str]:
    """
    Return the set of TemplateVMs that the updater should update.

    Find:
    * TemplateVMs tagged with SD_UPDATER_TAG ("sd-updater")
    * TemplateVMs that back hardcoded SYSTEM_VMS

    Notably this excludes the sd-base-debian-XX template, because
    nothing directly uses it.
    """
    # Lazy import: qubesadmin is a dom0-only system package, not available in
    # the CI venv.
    import qubesadmin

    app = qubesadmin.Qubes()
    app.cache_enabled = True

    templates = set()

    for vm in app.domains:
        if vm.klass != "TemplateVM":
            continue
        if "prohibit-start" in vm.features:
            # Someone has disabled this VM
            continue
        # Check for updater tag
        if SD_UPDATER_TAG in vm.tags:
            templates.add(vm.name)

    for name in SYSTEM_VMS:
        vm = app.domains[name]
        while vm.klass != "TemplateVM":
            vm = vm.template
        templates.add(vm.name)

    return templates


def cleanup_for_log(text: str) -> str:
    """
    Aesthetics-only formatting of log lines for text files:
        - removes ANSI formatting

    NOTE: this should not be assumed as a security hardening measure; input
    should already be sanitized.
    """
    return re.sub(r"\u001b\[.*?[@-~]", "", text)


def get_dom0_path(folder: str) -> str:
    return os.path.join(os.path.expanduser("~"), folder)


def run_full_install() -> UpdateStatus:
    """
    Re-apply the entire Salt config via securedrop-manage. Required to enforce
    VM state during major migrations, such as template consolidation.

    Only provisioned products are targeted, so that a product that is installed
    but was never provisioned (via `securedrop-manage apply`) is not provisioned
    here as a side effect.
    """
    product = get_provisioned_product()
    apply_cmd = ["securedrop-manage", "apply", "--target", product.value]
    apply_cmd_for_log = (" ").join(apply_cmd)
    sdlog.info(f"Running '{apply_cmd_for_log}' to apply full system state")
    try:
        output = subprocess.check_output(apply_cmd)
    except subprocess.CalledProcessError as e:
        sdlog.error(f"Failed to apply full system state. Please review {DETAIL_LOG_FILE}.")
        sdlog.error(str(e))
        clean_output = cleanup_for_log(e.output.decode("utf-8").strip())
        detail_log.error(f"Output from failed command: {apply_cmd_for_log}\n{clean_output}")
        return UpdateStatus.UPDATES_FAILED

    clean_output = cleanup_for_log(output.decode("utf-8").strip())
    detail_log.info(f"Output from command: {apply_cmd_for_log}\n{clean_output}")

    # Clean up flag requesting migration. Shell out since root created it.
    rm_flag_cmd = ["sudo", "rm", "-rf", MIGRATION_DIR]
    try:
        subprocess.check_call(rm_flag_cmd)
    except subprocess.CalledProcessError as e:
        sdlog.error("Failed to remove migration flag.")
        sdlog.error(str(e))
        return UpdateStatus.UPDATES_FAILED

    sdlog.info("Full system state successfully applied and migration flag cleared.")
    return UpdateStatus.UPDATES_OK


def migration_is_required() -> bool:
    """
    Check whether a full run of the Salt config via securedrop-manage is required.
    """
    result = False
    if os.path.exists(MIGRATION_DIR) and len(os.listdir(MIGRATION_DIR)) > 0:
        sdlog.info("Migration is required, will enforce full config during update")
        result = True
    return result


def apply_updates_dom0() -> UpdateStatus:
    """
    Apply updates to dom0
    """
    sdlog.info("Applying all updates to dom0")

    dom0_status = _check_updates_dom0()
    if dom0_status == UpdateStatus.UPDATES_REQUIRED:
        upgrade_results = _apply_updates_dom0()
    else:
        upgrade_results = UpdateStatus.UPDATES_OK
    return upgrade_results


def apply_updates_templates(
    progress_callback: Callable[[int], None] | None = None,
) -> UpdateStatus:
    """
    Apply updates to all TemplateVMs.
    """
    templates = _get_current_templates()
    sdlog.info(f"Applying all updates to VMs: {', '.join(templates)}")
    try:
        proc = _start_qubes_updater_proc(templates)
        assert proc.stdout is not None  # noqa: S101
        assert proc.stderr is not None  # noqa: S101
        result_update_status: dict[str, UpdateStatus] = {}
        stderr_thread = threading.Thread(
            target=_qubes_updater_parse_progress,
            args=(proc.stderr, result_update_status, templates, progress_callback),
        )
        stdout_thread = threading.Thread(target=_qubes_updater_parse_stdout, args=(proc.stdout,))
        stderr_thread.start()
        stdout_thread.start()

        while proc.poll() is None or stderr_thread.is_alive() or stdout_thread.is_alive():
            time.sleep(1)

        stderr_thread.join()
        stdout_thread.join()
        proc.stderr.close()
        proc.stdout.close()
        update_status = overall_update_status(result_update_status)
        if update_status == UpdateStatus.UPDATES_OK:
            sdlog.info("Template updates successful")
        else:
            sdlog.info("Template updates failed")
        return update_status

    except subprocess.CalledProcessError as e:
        sdlog.error(
            "An error has occurred updating templates. Please contact your administrator."
            f" See {DETAIL_LOG_FILE} for details."
        )
        sdlog.error(str(e))
        return UpdateStatus.UPDATES_FAILED


def _start_qubes_updater_proc(templates: Collection[str]) -> subprocess.Popen[str]:
    update_cmd = [
        "qubes-vm-update",
        "--apply-to-all",  # Enforce app qube restarts
        "--force-update",  # Bypass Qubes' staleness-dection and update all
        "--show-output",  # Update transaction details (goes to stdout)
        "--just-print-progress",  # Progress reporting (goes to stderr)
        "--targets",
        ",".join(templates),
    ]
    detail_log.info("Starting Qubes Updater with command: {}".format(" ".join(update_cmd)))
    return subprocess.Popen(
        update_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="ascii",  # Output should be ascii-enforced and pre-sanitized
        errors="replace",  # if 'ascii' encoding assumption wrong, replace with '?'
        text=True,
    )


def _qubes_updater_parse_stdout(stream: IO[str]) -> None:
    while True:
        # Already sanitized for terminal output by Qubes Updater
        line = stream.readline()
        if len(line) == 0:
            # Reached EOF
            break

        line = cleanup_for_log(line).rstrip()
        detail_log.info(f"[Qubes updater] {line}")


def _qubes_updater_parse_progress(
    stream: IO[str],
    result: dict[str, UpdateStatus],
    templates: Collection[str],
    progress_callback: Callable[[int], None] | None = None,
) -> None:
    update_progress: dict[str, int] = {}

    for template in templates:
        result[template] = UpdateStatus.UPDATES_IN_PROGRESS

    while True:
        # Already sanitized for terminal output by Qubes Updater
        line = stream.readline()
        if len(line) == 0:
            # Reached EOF
            break

        line = cleanup_for_log(line).rstrip()
        try:
            vm, status, info = line.split()
        except ValueError:
            sdlog.warning("Line in Qubes updater's output could not be parsed")
            continue

        if status == "updating":
            if update_progress.get(vm) is None:
                sdlog.info(f"Starting update on template: '{vm}'")
                update_progress[vm] = 0
            else:
                vm_progress = int(float(info))
                update_progress[vm] = vm_progress
                if progress_callback:
                    progress_callback(sum(update_progress.values()) // len(templates))

        # First time complete (status "done") may be repeated various times
        if status == "done" and result[vm] == UpdateStatus.UPDATES_IN_PROGRESS:
            result[vm] = UpdateStatus.from_qubes_updater_name(info)
            if result[vm] == UpdateStatus.UPDATES_OK:
                sdlog.info(f"Update successful for template: '{vm}'")
                update_progress[vm] = 100
            else:
                sdlog.error(f"Update failed for template: '{vm}'")


def _check_updates_dom0() -> UpdateStatus:
    """
    We need to reboot the system after every dom0 update. The update
    script does not tell us through its exit code whether updates were applied,
    and parsing command output can be brittle.

    For this reason, we check for available updates first. The result of this
    check is cached, so it does not incur a significant performance penalty.
    """
    try:
        subprocess.check_call(["sudo", "qubes-dom0-update", "--check-only"])
    except subprocess.CalledProcessError as e:
        sdlog.error("dom0 updates required, or cannot check for updates")
        sdlog.error(str(e))
        return UpdateStatus.UPDATES_REQUIRED

    sdlog.info("No updates available for dom0")
    return UpdateStatus.UPDATES_OK


def _apply_updates_dom0() -> UpdateStatus:
    """
    Apply updates to dom0. Any update to dom0 will require a reboot after
    the upgrade.
    """
    sdlog.info("Updating dom0")
    try:
        subprocess.check_call(["sudo", "qubes-dom0-update", "-y"])
    except subprocess.CalledProcessError as e:
        sdlog.error("An error has occurred updating dom0. Please contact your administrator.")
        sdlog.error(str(e))
        return UpdateStatus.UPDATES_FAILED

    sdlog.info("dom0 updates have been applied and a reboot is required.")
    return UpdateStatus.REBOOT_REQUIRED


def _write_last_updated_flags_to_disk() -> None:
    """
    Writes the time of last successful upgrade to dom0
    """
    current_date = str(datetime.now().strftime(DATE_FORMAT))

    flag_file_dom0_last_updated = get_dom0_path(FLAG_FILE_LAST_UPDATED_DOM0)

    try:
        sdlog.info(f"Setting last updated to {current_date} in dom0")
        if not os.path.exists(os.path.dirname(flag_file_dom0_last_updated)):
            os.makedirs(os.path.dirname(flag_file_dom0_last_updated))
        with open(flag_file_dom0_last_updated, "w") as f:
            f.write(current_date)
    except Exception as e:
        sdlog.error("Error writing last updated flag to dom0")
        sdlog.error(str(e))


def _write_updates_status_flag_to_disk(status: UpdateStatus) -> None:
    """
    Writes the latest SecureDrop Workstation update status to disk in dom0.
    """
    flag_file_path_dom0 = get_dom0_path(FLAG_FILE_STATUS_DOM0)

    try:
        sdlog.info(f"Setting update flag to {status.value} in dom0")
        if not os.path.exists(os.path.dirname(flag_file_path_dom0)):
            os.makedirs(os.path.dirname(flag_file_path_dom0))

        current_date = str(datetime.now().strftime(DATE_FORMAT))

        with open(flag_file_path_dom0, "w") as f:
            flag_contents = {"last_status_update": current_date, "status": status.value}
            json.dump(flag_contents, f)
    except Exception as e:
        sdlog.error("Error writing update status flag to dom0")
        sdlog.error(str(e))


def last_required_reboot_performed() -> bool:
    """
    Checks if the dom0 flag file indicates that a reboot is required, and
    if so, will check current uptime with the data at which the reboot
    was requested. This will be used by the _write_updates_status_flag_to_disk
    function to preserve the status UPDATES_REQUIRED instead of updating.
    """
    flag_contents = read_dom0_update_flag_from_disk()

    # No flag exists on disk (yet)
    if flag_contents is None:
        return True

    if int(flag_contents["status"]) == int(UpdateStatus.REBOOT_REQUIRED.value):
        reboot_time = datetime.strptime(flag_contents["last_status_update"], DATE_FORMAT)
        boot_time = datetime.now() - _get_uptime()

        # If we booted after the reboot time, the restart happened
        return boot_time >= reboot_time

    # previous run did not require reboot
    return True


def _get_uptime() -> timedelta:
    """
    Returns timedelta containing system (dom0) uptime.
    """
    with open("/proc/uptime") as f:
        uptime_str = f.read().split(" ")[0].strip()
    uptime = int(float(uptime_str))
    uptime_hours = uptime // 3600
    uptime_minutes = (uptime % 3600) // 60
    uptime_seconds = uptime % 60

    return timedelta(hours=uptime_hours, minutes=uptime_minutes, seconds=uptime_seconds)


def read_dom0_update_flag_from_disk() -> dict[str, Any] | None:
    """
    Read the SecureDrop Workstation update flag from disk in dom0. Returns
    the parsed JSON (with `status` and `last_status_update` keys) when the
    file exists and contains a recognized status, otherwise None.
    """
    flag_file_path_dom0 = get_dom0_path(FLAG_FILE_STATUS_DOM0)

    try:
        with open(flag_file_path_dom0) as f:
            contents = json.load(f)
            for status in UpdateStatus:
                if int(contents["status"]) == int(status.value):
                    return contents
    except Exception:
        sdlog.info("Cannot read dom0 status flag, assuming first run")
        return None

    return None


def overall_update_status(results: dict[str, UpdateStatus]) -> UpdateStatus:
    """
    Helper method that returns the worst-case status
    For now, simple logic for reboot required: If dom0 or fedora updates, a
    reboot will be required.
    """
    updates_failed = False
    updates_required = False
    reboot_required = False

    # Ensure the user has rebooted after the previous installer run required a reboot
    if not last_required_reboot_performed():
        return UpdateStatus.REBOOT_REQUIRED

    for result in results.values():
        if result == UpdateStatus.UPDATES_FAILED:
            updates_failed = True
        if result == UpdateStatus.UPDATES_IN_PROGRESS:
            updates_failed = True
        elif result == UpdateStatus.REBOOT_REQUIRED:
            reboot_required = True
        elif result == UpdateStatus.UPDATES_REQUIRED:
            updates_required = True

    if updates_failed:
        return UpdateStatus.UPDATES_FAILED
    if reboot_required:
        return UpdateStatus.REBOOT_REQUIRED
    if updates_required:
        return UpdateStatus.UPDATES_REQUIRED

    return UpdateStatus.UPDATES_OK


def enable_dom0_state() -> UpdateStatus:
    """
    Ensure the salt top files for all installed products are enabled, so
    their states are applied by apply_dom0_state().

    Historically this was necessary for users upgrading from pre-1.8.0 as
    we disabled the top file in %post to work around an updater bug.
    """
    product = get_installed_product()
    tops = []
    if product.contains_journalist:
        tops.append("securedrop_salt.sd-workstation")
    if product.contains_admin:
        tops.append("admin_salt.sd-admin")

    for top in tops:
        sdlog.info(f"Enabling dom0 top file {top}")
        cmd = ["sudo", "qubesctl", "top.enable", top]
        cmd_for_log = " ".join(cmd)
        try:
            output = subprocess.check_output(cmd)
            sdlog.info(f"dom0 top file {top} enabled")
            clean_output = cleanup_for_log(output.decode("utf-8").strip())
            detail_log.info(f"Output from command: {cmd_for_log}\n{clean_output}")
        except subprocess.CalledProcessError as e:
            sdlog.error(f"Failed to enable dom0 top file {top}. See {DETAIL_LOG_FILE} for details.")
            sdlog.error(str(e))
            clean_output = cleanup_for_log(e.output.decode("utf-8").strip())
            detail_log.error(f"Output from failed command: {cmd_for_log}\n{clean_output}")
            return UpdateStatus.UPDATES_FAILED

    return UpdateStatus.UPDATES_OK


def apply_dom0_state() -> UpdateStatus:
    """
    Applies the dom0 state to ensure dom0 and AppVMs are properly
    Configured. This will *not* enforce configuration inside the AppVMs.
    Here, we call qubectl directly (instead of through securedrop-manage) to
    ensure it is environment-specific.
    """
    sdlog.info("Applying dom0 state")

    product = get_provisioned_product()

    cmd = ["sudo", "qubesctl", "--show-output", "state.top", product.top]
    cmd_for_log = " ".join(cmd)
    try:
        output = subprocess.check_output(cmd)
        sdlog.info("Dom0 state applied")
        clean_output = cleanup_for_log(output.decode("utf-8").strip())
        detail_log.info(f"Output from command: {cmd_for_log}\n{clean_output}")
        return UpdateStatus.UPDATES_OK
    except subprocess.CalledProcessError as e:
        sdlog.error(f"Failed to apply dom0 state. See {DETAIL_LOG_FILE} for details.")
        sdlog.error(str(e))
        clean_output = cleanup_for_log(e.output.decode("utf-8").strip())
        detail_log.error(f"Output from failed command: {cmd_for_log}\n{clean_output}")
        return UpdateStatus.UPDATES_FAILED


def is_qubes_mid_upgrade() -> bool:
    """
    Detects if the system is in the middle of a dist. upgrade (e.g. 4.2 -> 4.3)

    This detects if STAGE 4 of qubes-dist-upgrade has not yet started.
    """
    # Lazy imports: these are dom0-only system packages, not available in CI venv
    import dnf
    import qubesadmin

    # If already past stages 1, 2 and 3 this should be the next Qubes version
    qubes_ver = dnf.rpm.detect_releasever("/")

    # But before stage 4, templates are still targetting the old qubes agent
    all_qubes = qubesadmin.Qubes().domains
    templates = [all_qubes[q_name] for q_name in _get_current_templates()]
    qube_agent_versions = [t.features.get("qubes-agent-version") for t in templates]

    # Any mismatch between dom0's version and the templates' agent version
    # is indicative of not yet having gone through STAGE 4 of the upgrade
    return any([qubes_ver != agent_ver for agent_ver in qube_agent_versions])


def should_launch_updater(interval: int) -> bool:
    status = read_dom0_update_flag_from_disk()

    if _valid_status(status):
        if _interval_expired(interval, status):
            sdlog.info("Update interval expired: launching updater.")
            return True
        if status["status"] == UpdateStatus.UPDATES_OK.value:
            sdlog.info("Updates OK and interval not expired, launching inbox.")
            return False
        if status["status"] == UpdateStatus.REBOOT_REQUIRED.value:
            if last_required_reboot_performed():
                sdlog.info("Required reboot performed, updating status and launching inbox.")
                _write_updates_status_flag_to_disk(UpdateStatus.UPDATES_OK)
                return False

            sdlog.info("Required reboot pending, launching updater")
            return True
        if status["status"] == UpdateStatus.UPDATES_REQUIRED.value:
            sdlog.info("Updates are required, launching updater.")
            return True
        if status["status"] == UpdateStatus.UPDATES_FAILED.value:
            sdlog.info("Preceding update failed, launching updater.")
            return True

        sdlog.info("Update status is unknown, launching updater.")
        return True

    sdlog.info("Update status not available, launching updater.")
    return True


def _valid_status(status: dict[str, Any] | None) -> TypeGuard[dict[str, Any]]:
    """
    status should contain 2 items, the update flag and a timestamp.
    """
    return status is not None and len(status) == 2


def _interval_expired(interval: int, status: dict[str, Any]) -> bool:
    """
    Check if specified update interval has expired.
    """

    try:
        update_time = datetime.strptime(status["last_status_update"], DATE_FORMAT)
    except ValueError:
        # Broken timestamp? run the updater.
        return True
    return (datetime.now() - update_time) >= timedelta(seconds=interval)


class UpdateStatus(Enum):
    """
    Standardizes return codes for update/upgrade methods
    """

    UPDATES_OK = "0"
    UPDATES_REQUIRED = "1"
    REBOOT_REQUIRED = "2"
    UPDATES_FAILED = "3"
    UPDATES_IN_PROGRESS = "4"

    @classmethod
    def from_qubes_updater_name(cls, name: str) -> UpdateStatus:
        """
        Maps qubes updater's terminology to SDW Updater one. Upstream code found in:
        https://github.com/QubesOS/qubes-desktop-linux-manager/blob/4afc35/qui/updater/utils.py#L199C25-L204C27
        """
        names = {
            "success": cls.UPDATES_OK,
            "error": cls.UPDATES_FAILED,
            "no_updates": cls.UPDATES_OK,
            "cancelled": cls.UPDATES_FAILED,
        }
        try:
            return names[name]
        except KeyError:
            sdlog.error("Qubes updater provided an invalid update status.")
            return cls.UPDATES_FAILED
