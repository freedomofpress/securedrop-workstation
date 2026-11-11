#!/usr/bin/python3
"""
Attach every newly plugged USB device to a new disposable based on
sd-admin-dvm, named sd-admin-usb-XXXX.

The disposable is tagged "sd-admin-usb", which lets sd-admin list it and
run commands in it (see 31-securedrop-admin.policy). It's removed
automatically once it shuts down.
"""

import asyncio
import logging
import secrets

import qubesadmin
import qubesadmin.events
from qubesadmin.device_protocol import DeviceAssignment, DeviceCategory, DeviceInfo
from qubesadmin.vm import QubesVM

DVM_TEMPLATE = "sd-admin-dvm"
TAG = "sd-admin-usb"

# Don't take keyboards and mice away from the user
SKIPPED_CATEGORIES = {DeviceCategory.Keyboard, DeviceCategory.Mouse, DeviceCategory.Input}

log = logging.getLogger("sd-admin-usb-attach")


def new_name(app: qubesadmin.Qubes) -> str:
    """Pick an unused sd-admin-usb-XXXX name"""
    while True:
        name = f"sd-admin-usb-{secrets.randbelow(9999) + 1}"
        if name not in app.domains:
            return name


def on_usb_added(app: qubesadmin.Qubes, backend: QubesVM, event: str, device: DeviceInfo) -> None:
    categories = {interface.category for interface in device.interfaces}
    if categories & SKIPPED_CATEGORIES:
        log.info("Skipping input device %s (%s)", device, device.description)
        return

    name = new_name(app)
    dispvm = app.add_new_vm("DispVM", name, "red", template=DVM_TEMPLATE)
    dispvm.auto_cleanup = True
    dispvm.tags.add(TAG)
    dispvm.start()
    dispvm.devices["usb"].attach(DeviceAssignment(device))
    log.info("Attached %s (%s) to %s", device, device.description, dispvm.name)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    app = qubesadmin.Qubes()
    dispatcher = qubesadmin.events.EventsDispatcher(app)
    dispatcher.add_handler(
        "device-added:usb",
        lambda *args, **kwargs: on_usb_added(app, *args, **kwargs),
    )
    asyncio.run(dispatcher.listen_for_events())


if __name__ == "__main__":
    main()
