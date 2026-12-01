"""
Import of the Submission Key's public key into sd-admin, from a USB drive.
"""

import subprocess

from qubesadmin import Qubes
from qubesadmin.exc import QubesException

from securedrop_manage import ManageException
from securedrop_manage.tails_import import SD_ADMIN_VM

SD_ADMIN_USB_VM = "sd-admin-usb"
IMPORT_SERVICE = "securedrop.ImportSubmissionPubKey"
# Returned by the service when sd-admin already has a key and it wasn't
# called with +overwrite
KEY_EXISTS_EXIT_CODE = 2
# Only the service's exit code is used. Like qvm-run without --pass-io, so
# nothing from sd-admin is read into dom0
NO_STDIO = {
    "stdin": subprocess.DEVNULL,
    "stdout": subprocess.DEVNULL,
    "stderr": subprocess.DEVNULL,
}


def import_submission_key() -> None:
    """
    Has sd-admin import the Submission Key's public key from a USB drive attached to
    sd-admin-usb. The two qubes talk to each other directly (see the
    securedrop.ImportSubmissionPubKey service in sd-admin), so the key never goes through dom0.
    """
    domains = Qubes().domains
    try:
        sd_admin = domains[SD_ADMIN_VM]
        sd_admin_usb = domains[SD_ADMIN_USB_VM]
    except KeyError as e:
        raise ManageException(
            f"{e.args[0]} does not exist. Provision the Admin Workstation before configuring it."
        ) from e

    # Start transfer source and targets
    try:
        sd_admin.start()
        sd_admin_usb.start()
    except QubesException as e:
        raise ManageException("Failed to start required qubes.") from e
    try:
        print(
            "Preparing to import the Submission Key from USB...\n\n\n"
            "1. Ensure that the USB containing the Submission Key's public key is connected.\n\n"
            f"2. Attach the USB to the {SD_ADMIN_USB_VM} qube\n"
        )
        response = input(
            "Please select the public key on the window that will pop up. Proceed (y/N)? "
        )
        if response.lower() != "y":
            print("Exiting.")
            return

        returncode = sd_admin.run_service(IMPORT_SERVICE, **NO_STDIO).wait()
        if returncode == KEY_EXISTS_EXIT_CODE:
            response = input(
                f"{SD_ADMIN_VM} already has a Submission Key. "
                "Replace it with the one from the USB (y/N)? "
            )
            if response.lower() != "y":
                print("Keeping the existing Submission Key.")
                return
            returncode = sd_admin.run_service(f"{IMPORT_SERVICE}+overwrite", **NO_STDIO).wait()
        if returncode != 0:
            raise ManageException(f"Failed to import the Submission Key into {SD_ADMIN_VM}")
        print("Please detach and disconnect the USB drive.")
    finally:
        # Also detaches the USB from it
        if sd_admin_usb.is_running():
            sd_admin_usb.shutdown()
