"""
Type definitions and parsers for the dom0 `config.json` file.

Each dataclass here is constructed via `<Type>.parse(raw)`, which validates a
raw dict (typically the output of `json.load`) and returns a frozen, fully-typed
value. Once a `JournalistConfig` exists, every field is the type its annotation says
it is — the parser is the validator.
"""

import re
from dataclasses import MISSING, asdict, dataclass, field, fields
from typing import Any, Literal, Self, cast

TOR_V3_HOSTNAME_REGEX = r"^[a-z2-7]{56}\.onion$"
TOR_V3_AUTH_REGEX = r"^[A-Z2-7]{52}$"
SUBMISSION_KEY_FPR_REGEX = r"^[a-fA-F0-9]{40}$"

Environment = Literal["prod", "staging", "dev"]
_ENVIRONMENTS: tuple[Environment, ...] = ("prod", "staging", "dev")


class ValidationError(Exception):
    """Raised when a raw config dict cannot be parsed into a typed config object."""


def _parse_environment(raw: dict[str, Any]) -> Environment:
    if "environment" not in raw:
        raise ValidationError("'environment' is not defined in config.json")
    env_raw = raw["environment"]
    if env_raw not in _ENVIRONMENTS:
        raise ValidationError(f"Invalid environment: {env_raw}")
    return cast(Environment, env_raw)


@dataclass(frozen=True)
class HidservConfig:
    """Information about the Onion service for the Journalist Interface"""

    hostname: str
    key: str

    @classmethod
    def parse(cls, raw: Any) -> "HidservConfig":
        if not isinstance(raw, dict):
            raise ValidationError("'hidserv' must be a JSON object")
        if "hostname" not in raw:
            raise ValidationError("hidden service hostname is not defined in config.json")
        hostname = raw["hostname"]
        if not isinstance(hostname, str) or not re.match(TOR_V3_HOSTNAME_REGEX, hostname):
            raise ValidationError("Invalid hidden service hostname specified")
        if "key" not in raw:
            raise ValidationError("hidden service key is not defined in config.json")
        key = raw["key"]
        if not isinstance(key, str) or not re.match(TOR_V3_AUTH_REGEX, key):
            raise ValidationError("Invalid hidden service key specified")
        return cls(hostname=hostname, key=key)


DEFAULT_SD_ADMIN_GB = 10


@dataclass(frozen=True)
class VmSizes:
    """
    Base class for per-VM config for customizing private storage volumes (in GiB).

    Each field is named after a VM (with `_` in place of `-`). Fields without a
    default are required; fields with one are optional and fall back to it.
    """

    @classmethod
    def parse(cls, raw: Any) -> Self:
        if not isinstance(raw, dict):
            raise ValidationError("'vmsizes' must be a JSON object")
        sizes: dict[str, int] = {}
        for f in fields(cls):
            vm_name = f.name.replace("_", "-")
            size = raw.get(f.name, f.default)
            if size is MISSING:
                raise ValidationError(
                    f"Private volume size of {vm_name} must be defined in config.json"
                )
            # `bool` is a subclass of `int`; reject it explicitly so True/False can't pose as 1/0.
            if isinstance(size, bool) or not isinstance(size, int):
                raise ValidationError(f"Private volume size of {vm_name} must be an integer value.")
            sizes[f.name] = size
        return cls(**sizes)

    def by_vm_name(self) -> dict[str, int]:
        """Map each VM name (e.g. "sd-app") to its configured size in GiB."""
        return {key.replace("_", "-"): size for key, size in asdict(self).items()}


@dataclass(frozen=True)
class JournalistVmSizes(VmSizes):
    """Per-VM config for customizing journalist private storage volumes; all required"""

    sd_app: int
    sd_log: int


@dataclass(frozen=True)
class JournalistConfig:
    """Wrapper object to encapsulate the entirety of a journalist's dom0 config.json"""

    submission_key_fpr: str
    hidserv: HidservConfig
    environment: Environment
    vmsizes: JournalistVmSizes

    @classmethod
    def parse(cls, raw: Any) -> "JournalistConfig":
        if not isinstance(raw, dict):
            raise ValidationError("config.json must contain a JSON object at the top level")
        if "submission_key_fpr" not in raw:
            raise ValidationError("'submission_key_fpr' is not defined in config.json")
        fpr = raw["submission_key_fpr"]
        if not isinstance(fpr, str) or not re.match(SUBMISSION_KEY_FPR_REGEX, fpr):
            raise ValidationError("Invalid PGP key fingerprint specified")
        if "hidserv" not in raw:
            raise ValidationError("'hidserv' is not defined in config.json")
        hidserv = HidservConfig.parse(raw["hidserv"])
        environment = _parse_environment(raw)
        if "vmsizes" not in raw:
            raise ValidationError("Private volume sizes ('vmsizes') are not defined in config.json")
        vmsizes = JournalistVmSizes.parse(raw["vmsizes"])
        return cls(
            submission_key_fpr=fpr,
            hidserv=hidserv,
            environment=environment,
            vmsizes=vmsizes,
        )


@dataclass(frozen=True)
class AdminVmSizes(VmSizes):
    """Per-VM config for customizing admin private storage volumes; all optional"""

    sd_admin: int = DEFAULT_SD_ADMIN_GB


@dataclass(frozen=True)
class AdminConfig:
    """The subset of config.json used by the admin workstation"""

    environment: Environment
    vmsizes: AdminVmSizes = field(default_factory=AdminVmSizes)

    @classmethod
    def parse(cls, raw: Any) -> "AdminConfig":
        if not isinstance(raw, dict):
            raise ValidationError("config.json must contain a JSON object at the top level")
        vmsizes = AdminVmSizes.parse(raw["vmsizes"]) if "vmsizes" in raw else AdminVmSizes()
        return cls(environment=_parse_environment(raw), vmsizes=vmsizes)
