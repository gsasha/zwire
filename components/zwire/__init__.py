"""ESPHome external component for Zwire (two-chip ESP32-C6 Zigbee-over-Wi-Fi bridge).

Z firmware (zwire_z_blob.h) is bundled directly inside the component on release tags
(release-v*) and compiled into W's flash — no network download occurs during ESPHome
compile or device install.
"""
from pathlib import Path
import re
import shutil

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components.esp32 import add_idf_sdkconfig_option
from esphome.const import CONF_ID
from esphome.core import CORE

CODEOWNERS = ["@gsasha"]
DEPENDENCIES = ["esp32", "wifi"]

CONF_LINK_KEY = "link_key"
CONF_PEERS = "peers"
CONF_LQI = "lqi"
CONF_AUTO_FLASH = "auto_flash"
CONF_AUTO_PROVISION = "auto_provision"
CONF_AUTO_ENABLE = "auto_enable"
CONF_SPLIT_CHANNEL = "split_channel"
CONF_PREFER_RSSI = "prefer_rssi"
CONF_DROP_PEER_RADIO = "drop_peer_radio"
CONF_Z_BLOB_PATH = "z_blob_path"
CONF_FACTORY_MODE = "factory_mode"

zwire_ns = cg.esphome_ns.namespace("zwire")
ZwireComponent = zwire_ns.class_("ZwireComponent", cg.Component)

_HEX32_RE = re.compile(r"^[0-9a-fA-F]{32}$")


def _validate_link_key(value):
    value = cv.string(value)
    if not _HEX32_RE.match(value):
        raise cv.Invalid("link_key must be exactly 32 hex characters (16 bytes for AES-128-GCM)")
    if all(c == "0" for c in value):
        raise cv.Invalid("link_key must not be all zeros")
    return value


def _validate_split_channel(value):
    value = cv.int_(value)
    if value != 0 and not (11 <= value <= 26):
        raise cv.Invalid("split_channel must be 0 (off) or an 802.15.4 channel in 11..26")
    return value


def _validate_prefer_rssi(value):
    value = cv.int_(value)
    if value != 0 and not (-100 <= value <= -30):
        raise cv.Invalid("prefer_rssi must be 0 (off) or a negative RSSI threshold in -100..-30 dBm")
    return value


def _validate_config(config):
    factory = config[CONF_FACTORY_MODE]
    has_key = CONF_LINK_KEY in config
    if factory:
        if has_key:
            raise cv.Invalid("factory_mode: true must not set a link_key (UDP wire stays disabled until adopted)")
        if config[CONF_AUTO_ENABLE]:
            raise cv.Invalid("factory_mode: true requires auto_enable: false")
    else:
        if not has_key:
            raise cv.Invalid("link_key is required unless factory_mode: true")
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(ZwireComponent),
            cv.Optional(CONF_FACTORY_MODE, default=False): cv.boolean,
            cv.Optional(CONF_LINK_KEY): _validate_link_key,
            cv.Optional(CONF_PEERS, default=[]): cv.ensure_list(cv.string),
            cv.Optional(CONF_LQI, default=60): cv.int_range(min=0, max=255),
            cv.Optional(CONF_AUTO_FLASH, default=True): cv.boolean,
            cv.Optional(CONF_AUTO_PROVISION, default=True): cv.boolean,
            cv.Optional(CONF_AUTO_ENABLE, default=False): cv.boolean,
            cv.Optional(CONF_SPLIT_CHANNEL, default=0): _validate_split_channel,
            cv.Optional(CONF_PREFER_RSSI, default=0): _validate_prefer_rssi,
            cv.Optional(CONF_DROP_PEER_RADIO, default=False): cv.boolean,
            cv.Optional(CONF_Z_BLOB_PATH): cv.file_,
        }
    ).extend(cv.COMPONENT_SCHEMA),
    _validate_config,
)


def _locate_header(name: str, comp_dir: Path) -> Path:
    for candidate in (comp_dir / name, comp_dir.parent.parent / "esphome" / name):
        if candidate.is_file():
            return candidate
    raise cv.Invalid(
        f"Missing required Zwire header '{name}' in {comp_dir}. "
        "Use a release tag (release-v*, which bundles zwire_z_blob.h) or run zchip/build.sh first."
    )


async def to_code(config):
    comp_dir = Path(__file__).resolve().parent
    src_dir = Path(CORE.relative_build_path("src"))
    src_dir.mkdir(parents=True, exist_ok=True)

    # Copy bundled Zwire headers directly into the build's src/ directory (no external downloads).
    for hdr in ("zwire_link.h", "zwire_flasher.h", "zwire_w.h"):
        shutil.copy2(_locate_header(hdr, comp_dir), src_dir / hdr)

    if CONF_Z_BLOB_PATH in config:
        z_blob = Path(CORE.relative_config_path(config[CONF_Z_BLOB_PATH]))
    else:
        z_blob = _locate_header("zwire_z_blob.h", comp_dir)
    shutil.copy2(z_blob, src_dir / "zwire_z_blob.h")

    # Required ESP-IDF options for UDP burst headroom and hardware AES-128-GCM via PSA Crypto.
    add_idf_sdkconfig_option("CONFIG_LWIP_UDP_RECVMBOX_SIZE", 32)
    add_idf_sdkconfig_option("CONFIG_MBEDTLS_GCM_C", True)
    add_idf_sdkconfig_option("CONFIG_PSA_WANT_ALG_GCM", True)
    add_idf_sdkconfig_option("CONFIG_PSA_WANT_KEY_TYPE_AES", True)

    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    peers_csv = ",".join(config[CONF_PEERS])
    cg.add(var.set_peers(peers_csv))
    cg.add(var.set_link_key(config.get(CONF_LINK_KEY, "")))
    cg.add(var.set_lqi(config[CONF_LQI]))
    cg.add(var.set_auto_flash(config[CONF_AUTO_FLASH]))
    cg.add(var.set_auto_provision(config[CONF_AUTO_PROVISION]))
    cg.add(var.set_auto_enable(config[CONF_AUTO_ENABLE]))
    cg.add(var.set_split_channel(config[CONF_SPLIT_CHANNEL]))
    cg.add(var.set_prefer_rssi(abs(config[CONF_PREFER_RSSI])))
    cg.add(var.set_drop_peer_radio(config[CONF_DROP_PEER_RADIO]))
