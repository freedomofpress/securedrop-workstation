import pytest
from qubesadmin.app import VMCollection
from qubesadmin.vm import QubesVM

from tests.base import (
    JOURNALIST_TAG,
    SD_INBOX_TEMPLATE,
    SD_JOURNALIST_VMS,
    SD_TAG,
    SD_UNTAGGED_DEPRECATED_VMS,
    SD_VIEWER_TEMPLATE,
)
from tests.markers import needs_journalist


@needs_journalist
class TestJournalist:
    @pytest.mark.provisioning
    def test_all_journalist_vms_present(
        self, all_vms: VMCollection, journalist_tagged_vms: list[QubesVM]
    ) -> None:
        """
        Confirm that all SDW-managed VMs are present on the system.
        Seeks to detect errors in provisioning that result in VMs
        failing to be created. Compares to a hardcoded list in fixtures.
        """
        journalist_vm_names = {vm.name for vm in journalist_tagged_vms}
        expected_vm_names = set(SD_JOURNALIST_VMS)

        assert journalist_vm_names == expected_vm_names

        # Check for untagged VMs
        for vm_name in SD_UNTAGGED_DEPRECATED_VMS:
            assert all_vms.get(vm_name) is None, f"Qube '{vm_name}' expected"

    @pytest.mark.provisioning
    def test_sd_inbox_template(self, all_vms: VMCollection) -> None:
        """
        Confirm that the "inbox" version of the SDW TemplateVM is configured correctly.
        """
        vm = all_vms[SD_INBOX_TEMPLATE]
        assert vm.netvm is None
        assert SD_TAG in vm.tags
        assert JOURNALIST_TAG in vm.tags

    @pytest.mark.provisioning
    def test_sd_viewer_template(self, all_vms: VMCollection) -> None:
        """
        Confirm that the "viewer" version of the SDW TemplateVM is configured correctly.
        """
        vm = all_vms[SD_VIEWER_TEMPLATE]
        assert vm.netvm is None
        assert SD_TAG in vm.tags
        assert JOURNALIST_TAG in vm.tags


@pytest.mark.provisioning
def test_expected_persistence(product_tagged_vms: list[QubesVM]) -> None:
    """Make sure SD qubes are either disposable or have custom-persist enabled"""
    for qube in product_tagged_vms:
        if qube.klass == "DispVM":
            continue

        elif qube.klass == "AppVM" and qube.template_for_dispvms:
            # Persistence is acceptable because disposable templates are not
            # expected to be used directly. We could explore setting custom-persist,
            # just to ensure no state is kept.
            continue

        elif qube.klass == "AppVM" and not qube.template_for_dispvms:
            # 1. Custom persist must be enabled
            assert qube.features.get("service.custom-persist", False)

            # 2. Must have at least one entry, setting which files/dirs to persist
            assert any(feat.startswith("custom-persist.") for feat in qube.features)

        elif qube.klass == "TemplateVM":
            # Everything in a template is expected to persist
            continue

        else:
            pytest.fail(f"Qube of unexpected type: {qube.name}")


@pytest.mark.provisioning
def test_default_dispvm(product_tagged_vms: list[QubesVM]) -> None:
    """Verify the default DispVM is none for all except sd-app and sd-devices"""
    for vm in product_tagged_vms:
        if vm.name == "sd-app":
            assert vm.default_dispvm is not None
            assert vm.default_dispvm.name == "sd-viewer"
        else:
            assert vm.default_dispvm is None, f"{vm.name} has dispVM set"
