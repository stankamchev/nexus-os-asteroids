# SPDX-License-Identifier: MIT
import os

RUN = os.environ.get("NEXUS_ALARM_RUN", "/run/nexus-alarm")
STATE = os.environ.get("NEXUS_ALARM_STATE", "/var/lib/nexus-alarm")
SHARE = os.environ.get("NEXUS_ALARM_SHARE", "/usr/share/nexus-alarm")
SOCKET = RUN + "/socket"
