import importlib.machinery
import importlib.util
import json
import os
import secrets
import string
import subprocess
import warnings
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import dnf
import pytest
import systemd.journal
from qubesadmin import Qubes
from qubesadmin.app import VMCollection
from qubesadmin.features import Features
from qubesadmin.vm import QubesVM

from securedrop_manage.config_types import JournalistConfig
from securedrop_manage.products import PRODUCTS_PATH
from tests.base import (
    CURRENT_FEDORA_TEMPLATE,
    SD_ADMIN_TEMPLATE,
    SD_INBOX_TEMPLATE,
    SD_TEMPLATE_BASE,
    SD_VIEWER_TEMPLATE,
    is_admin_qube,
    is_journalist_qube,
    is_workstation_qube,
)
from tests.dom0_stubs import IN_DOM0

EXPECTED_INSTALLED_PRODUCT = os.environ.get("EXPECTED_INSTALLED_PRODUCT")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """
    Skip uninstall tests unless explicitly asked for

    Uninstalled system for obvious reasons isn't a state that can be tested
    just like everything else
    """
    if "uninstall" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason='Tests marked with "uninstall" must be explicitly run')
    for item in items:
        if "uninstall" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def readable_qube_repr() -> Iterator[None]:
    """
    Show qube names in test failures (#1974)

    Pytest prints objects with repr(), which in the default case prints the
    object's memory address, thus making it difficult to see what happened
    in test results.

    Print them as "sd-app" and "<features of sd-app>" instead.
    """
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(QubesVM, "__repr__", lambda qube: qube.name)
        mp.setattr(Features, "__repr__", lambda features: f"<features of {features.vm.name}>")
        yield


@pytest.hookimpl(trylast=True)  # run after junitxml has written the report
def pytest_sessionfinish(session: pytest.Session) -> None:
    """
    Make the JUnit XML report ASCII-only (#1973)

    OpenQA's JunitXML can't handle UTF-8. Typically OpenQA tests would call
    `iconv ascii//translit` over the raw report, which can turn characters
    like “ into a bare ". This would break the XML if any individual test
    included these characters (not to mention, propensity of injection).

    This function does the ascii conversion per test report. This way the
    report generation can do the proper quoting inside each test.
    """

    # Skip when "--junitxml=" report was not requested
    xmlpath = getattr(session.config.option, "xmlpath", None)
    if not xmlpath or hasattr(session.config, "workerinput"):
        return

    def to_ascii(text: str) -> str:
        if text.isascii():
            return text
        cmd = ["iconv", "-f", "utf8", "-t", "ascii//translit"]
        result = subprocess.run(cmd, input=text.encode(), capture_output=True, check=False)
        return result.stdout.decode()

    tree = ET.parse(xmlpath)  # noqa: S314 (pytest's own report, not untrusted)
    for element in tree.iter():
        if element.text:
            element.text = to_ascii(element.text)
        if element.tail:
            element.tail = to_ascii(element.tail)
        for key, value in element.attrib.items():
            element.set(key, to_ascii(value))

    # Last check if report is full ascii
    if not ET.tostring(tree.getroot(), encoding="unicode").isascii():
        raise RuntimeError(f"JUnit report {xmlpath} still has non-ASCII characters")

    # Save modified XML report
    tree.write(xmlpath, encoding="us-ascii", xml_declaration=True)


@pytest.fixture(scope="session")
def needs_dom0() -> None:
    """
    Skip the test unless running in dom0

    Fixtures that need dom0 should depend on this. Tests that need dom0 without
    using such a fixture can use `@needs_dom0` from tests.markers.
    """
    if not IN_DOM0:
        pytest.skip("requires dom0")


@pytest.fixture(scope="session")
def needs_journalist(needs_dom0: None) -> None:
    """Skip the test unless the Journalist Workstation product is installed"""
    if not (PRODUCTS_PATH / "journalist-workstation.json").is_file():
        if EXPECTED_INSTALLED_PRODUCT in ["journalist", "all"]:
            pytest.fail("journalist workstation expected but not installed")
        else:
            pytest.skip("requires Journalist Workstation")


@pytest.fixture(scope="session")
def needs_admin(needs_dom0: None) -> None:
    """Skip the test unless the Admin Workstation product is installed"""
    if not (PRODUCTS_PATH / "admin-workstation.json").is_file():
        if EXPECTED_INSTALLED_PRODUCT in ["admin", "all"]:
            pytest.fail("admin workstation expected but not installed")
        else:
            pytest.skip("requires Admin Workstation")


@pytest.fixture(scope="session")
def proj_root() -> os.PathLike[Any]:
    return Path(__file__).parent.parent


@pytest.fixture
def token() -> str:
    """Random string, to avoid collisions with other test runs"""
    return "".join(secrets.choice(string.ascii_uppercase) for _ in range(10))


@pytest.fixture(autouse=True)
def load_non_standard_module() -> Callable[[os.PathLike[Any]], ModuleType]:
    """
    Fixture factory for loading a non-standard python modules

     This is necessary as a workaround for files that do not follow standard Python
     module naming conventions, in particular:
       1. Files NOT ending in '.py'
       2. Dashes ('-') in file names

    Example:

    .. code-block:: python

        @pytest.fixture()
        def custom_module(load_non_standard_module):
            return load_non_standard_module("/usr/bin/custom-module")

        def test_foo(custom_module):
            custom_module.custom_fn()
    """

    def _load_non_standard_module(module_path: os.PathLike) -> ModuleType:
        # Optional: pythonify the module name. In practice this does not matter since
        # the fixture effectively acts as the module reference
        module_name = Path(module_path).stem.replace(".", "_").replace("-", "_")

        # NOTE loader needed since 'importlib.util.spec_from_file_location' only
        # works with '.py' files and RPC service does not have an extension
        loader = importlib.machinery.SourceFileLoader(module_name, str(module_path))
        spec = importlib.util.spec_from_loader(module_name, loader)
        assert spec is not None
        assert spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    return _load_non_standard_module


@pytest.fixture
def qubes_ver(needs_dom0: None) -> str:
    return dnf.rpm.detect_releasever("/")


@pytest.fixture(scope="session")
def mock_block_device(all_vms: VMCollection, worker_id: str, testrun_uid: str) -> Iterator[str]:
    """
    Creates a block device, exposed by sys-usb

    Useful for testing device attachment logic.
    """
    backend_qube = all_vms["sys-usb"]

    # Create file-backed device unique to workers to avoid xdist conflicts
    mock_device_path = f"/tmp/{worker_id}-{testrun_uid}.img"
    backend_qube.run(f"touch {mock_device_path}")
    backend_qube.run(f"sudo losetup -f {mock_device_path}")

    # Obtain path of newly created device. QubesVM.run() returns (stdout, stderr)
    # as bytes, so unwrap to str. Format of stdout: "/dev/loopX\n".
    cmd_get_device_path = f"losetup --associated {mock_device_path} --output NAME --noheadings"
    device_path = backend_qube.run(cmd_get_device_path)[0].decode().strip()

    # Return qvm-block format: BACKEND:DEVID
    yield f"{backend_qube.name}:{device_path.removeprefix('/dev/')}"

    # Remove device
    backend_qube.run(f"sudo losetup -d {device_path}")


@pytest.fixture(scope="session")
def journalist_config(needs_journalist: None, proj_root: os.PathLike) -> JournalistConfig:
    """Make the journalist's dom0 "config.json" available to tests."""
    with open(os.path.join(proj_root, "config.json")) as c:
        config = json.load(c)
        # TODO: in the future, when "config.json" does not include an env declaration,
        # If the "environment" key is absent from the "config.json" file, assume prod,
        # as a sane default. Dev environments will have it set explicitly.
        if "environment" not in config:
            warnings.warn("no 'environment' detected in config.json, assuming prod", stacklevel=2)
            config["environment"] = "prod"
    return JournalistConfig.parse(config)


@pytest.fixture(scope="session")
def shared_config_environment(needs_dom0: None, proj_root: os.PathLike) -> str:
    """Make the dom0 "config.json" environment available to tests.

    This works on both journalist or admin workstations.
    """
    with open(os.path.join(proj_root, "config.json")) as c:
        config = json.load(c)
    return config.get("environment", "prod")


@pytest.fixture
def all_vms(needs_dom0: None) -> VMCollection:
    """Obtain all qubes present in the system"""
    return Qubes().domains


@pytest.fixture
def sdw_tagged_vms(needs_journalist: None, all_vms: VMCollection) -> list[QubesVM]:
    """Obtain all SecureDrop Workstation-exclusive qubes that are provisioned

    TODO: this should depend on both needs_journalist+needs_admin or neither
    """
    return list(filter(is_workstation_qube, all_vms))


@pytest.fixture
def journalist_tagged_vms(needs_journalist: None, all_vms: VMCollection) -> list[QubesVM]:
    """Obtain all Journalist qubes that are provisioned"""
    return list(filter(is_journalist_qube, all_vms))


@pytest.fixture
def admin_tagged_vms(needs_admin: None, all_vms: VMCollection) -> list[QubesVM]:
    """Obtain all Admin qubes that are provisioned"""
    return list(filter(is_admin_qube, all_vms))


@pytest.fixture(scope="session", autouse=True)
def cleanup(request: pytest.FixtureRequest) -> Iterator[None]:
    """
    Handles all post-test teardown logic. Mostly that's just shutting down TemplateVMs
    that may have been booted to inspect package state.
    """
    # Yield to wait for test execution to finish
    yield

    if not IN_DOM0:
        return

    # After test suite finishes, run teardown logic.
    app = Qubes()
    for vm_name in [
        SD_TEMPLATE_BASE,
        SD_VIEWER_TEMPLATE,
        SD_INBOX_TEMPLATE,
        SD_ADMIN_TEMPLATE,
        CURRENT_FEDORA_TEMPLATE,
    ]:
        try:
            vm = app.domains[vm_name]
            if vm.is_running():
                vm.shutdown()
        except KeyError:
            pass


@pytest.fixture
def qubesd_log(needs_dom0: None) -> Iterator[str]:
    # Obtain journal entries to dig down into expected Qubes-daemon error
    journal = systemd.journal.Reader()
    journal.add_match(_SYSTEMD_UNIT="qubesd.service")
    journal.seek_realtime(datetime.now())

    def _entry_generator(journal: systemd.journal.Reader) -> Iterator[str]:
        for entry in journal:
            yield entry.get("MESSAGE")

    return _entry_generator(journal)
