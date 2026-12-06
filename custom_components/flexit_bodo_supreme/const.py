"""Constants for the Flexit Bodø Supreme integration (extended fork)."""
from __future__ import annotations

DOMAIN = "flexit_bodo_supreme"

CONF_DEVICE_ID = "device_id"
CONF_PIN = "pin"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_NAME = "Bad vifte"
DEFAULT_PORT = 4000
DEFAULT_PIN = "1111"

# Polling faster than ~30 s makes the air quality reading misbehave (seen by
# Homey users); 90 s is the recommended value.
DEFAULT_SCAN_INTERVAL = 90
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 600

UDP_TIMEOUT = 3.0
UDP_RETRIES = 2

# Quiet bath ("stille bad"): humidity control is paused for this long.
DEFAULT_QUIET_MINUTES = 120
MIN_QUIET_MINUTES = 5
MAX_QUIET_MINUTES = 480

MANUFACTURER = "Flexit"
MODEL = "Bodø Supreme"

SERVICE_START_QUIET_BATH = "start_quiet_bath"
