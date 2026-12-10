"""
Utility to verify that SecureDrop Journalist and Admin Workstation configs are properly structured
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from qubesadmin import Qubes

from securedrop_manage import (
    CONFIG_FILENAME,
    SUBMISSION_KEY_FILENAME,
    ManageException,
)
from securedrop_manage.config_types import AdminConfig, JournalistConfig, ValidationError
from securedrop_manage.products import Product


def validate_config(path: Path, product: Product) -> None:
    try:
        if product.contains_journalist:
            JournalistConfigValidator(path)
        if product.contains_admin:
            AdminConfigValidator(path)
    except ValidationError:
        raise ManageException("Error while validating configuration")


def check_existing_vmsize(app: Qubes, vm_name: str, size_gb: int) -> None:
    """Reject a configured size (in GiB) that would shrink the VM's existing private volume."""
    if vm_name not in app.domains:
        return
    vol = app.domains[vm_name].volumes["private"]
    if vol.size > size_gb * 1024 * 1024 * 1024:
        raise ValidationError(f"{vm_name} private volume is already bigger than configuration.")


class JournalistConfigValidator:
    """
    Structural validation of `config.json` lives in `securedrop_manage.config_types`; see
    `JournalistConfig.parse`. The class below additionally cross-checks the config
    against on-disk state: the Submission secret key file and existing
    private volumes for Qubes AppVMs.
    """

    def __init__(self, config_base_dir: str | os.PathLike[str] | None = None) -> None:
        if config_base_dir:
            self.config_filepath = os.path.join(config_base_dir, CONFIG_FILENAME)
            self.secret_key_filepath = os.path.join(config_base_dir, SUBMISSION_KEY_FILENAME)
        else:
            self.config_filepath = CONFIG_FILENAME
            self.secret_key_filepath = SUBMISSION_KEY_FILENAME
        self.confirm_config_file_exists()
        self.config: JournalistConfig = JournalistConfig.parse(self.read_config_file())
        self.confirm_submission_privkey_file()
        self.confirm_submission_privkey_fingerprint()
        self.validate_existing_size()

    def confirm_config_file_exists(self) -> None:
        if not os.path.exists(self.config_filepath):
            raise ValidationError(
                f"Config file does not exist: {self.config_filepath}. "
                "Create from config.json.example"
            )

    def confirm_submission_privkey_file(self) -> None:
        """
        Import privkey into temporary keyring, to validate.
        """
        if not os.path.exists(self.secret_key_filepath):
            raise ValidationError(f"PGP secret key file not found: {self.secret_key_filepath}")
        with open(self.secret_key_filepath) as f:
            for line in f:
                sline = line.strip()
                if not sline:
                    # Whitespace at top of file
                    continue
                if sline.startswith("-----BEGIN PGP PRIVATE KEY BLOCK-----"):
                    # Good enough; it is imported later to check it's well-formed
                    break
                else:
                    # Expecting a file with an armored secret key only
                    raise ValidationError(
                        "PGP secret key file provided is not an armored private key"
                    )
        gpg_cmd = ["gpg", "--import", self.secret_key_filepath]
        result = False
        with tempfile.TemporaryDirectory() as d:
            gpg_env = {"GNUPGHOME": d}
            # Call out to gpg to confirm it's a valid keyfile
            try:
                subprocess.check_output(gpg_cmd, env=gpg_env, stderr=subprocess.STDOUT)
                result = True
            except subprocess.CalledProcessError as err:
                if err.output and "No pinentry" in err.output.decode():
                    raise ValidationError("PGP key is passphrase-protected.")
                # Otherwise, continue; "result" is checked next
        if not result:
            raise ValidationError(f"PGP secret key is not valid: {self.secret_key_filepath}")

    def confirm_submission_privkey_fingerprint(self) -> None:
        """Cross-check the configured fingerprint against the on-disk key file."""
        gpg_cmd = ["gpg2", "--show-keys", self.secret_key_filepath]
        try:
            out = subprocess.check_output(gpg_cmd, stderr=subprocess.STDOUT).decode(
                sys.stdout.encoding
            )
            match = f"      {self.config.submission_key_fpr}"
            if not re.search(match, out):
                raise ValidationError("Configured fingerprint does not match key!")

        except subprocess.CalledProcessError as e:
            raise ValidationError(f"Key validation failed: {e.output.decode(sys.stdout.encoding)}")

    def read_config_file(self) -> Any:
        with open(self.config_filepath) as f:
            return json.load(f)

    def validate_existing_size(self) -> None:
        """Reject configs that would shrink an existing private volume."""
        app = Qubes()
        check_existing_vmsize(app, "sd-app", self.config.vmsizes.sd_app)
        check_existing_vmsize(app, "sd-log", self.config.vmsizes.sd_log)


class AdminConfigValidator:
    """
    The admin workstation only needs a subset of `config.json`, which is
    validated by `AdminConfigValidator`. The file is optional there, defaulting
    to the prod environment and a 10GiB sd-admin private volume. Like
    `JournalistConfigValidator`, it also rejects configs that would shrink an
    existing private volume.
    """

    def __init__(self, config_base_dir: str | os.PathLike[str]) -> None:
        self.config_filepath = os.path.join(config_base_dir, CONFIG_FILENAME)
        self.config: AdminConfig
        if os.path.exists(self.config_filepath):
            with open(self.config_filepath) as f:
                self.config = AdminConfig.parse(json.load(f))
        else:
            # config.json is optional for the admin workstation
            self.config = AdminConfig(environment="prod")
        self.validate_existing_size()

    def validate_existing_size(self) -> None:
        """Reject configs that would shrink an existing private volume."""
        check_existing_vmsize(Qubes(), "sd-admin", self.config.vmsizes.sd_admin)
