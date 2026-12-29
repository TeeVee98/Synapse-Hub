#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Standalone command builder shared by the mobile example and the Hub."""

from typing import Any, Dict, List


class MobileInterruptSimulator:
    """Build Android interruption commands without executing them."""

    @staticmethod
    def get_interrupt_commands(interrupt_type: str, **kwargs: Any) -> List[str]:
        """Returns CLI commands to trigger physical device interruptions."""
        phone = kwargs.get("phone", "0901234567")
        msg = kwargs.get("message", "Synapse QA Emergency Alert")
        level = kwargs.get("battery_level", 5)

        dispatch: Dict[str, List[str]] = {
            "incoming_call": [f"adb emu gsm call {phone}"],
            "sms": [f'adb emu sms send {phone} "{msg}"'],
            "battery_low": [
                "adb shell dumpsys battery unplug",
                f"adb shell dumpsys battery set level {level}",
            ],
            "battery_reset": ["adb shell dumpsys battery reset"],
            "network_drop": [
                "adb shell svc wifi disable",
                "adb shell svc data disable",
            ],
            "network_restore": [
                "adb shell svc wifi enable",
                "adb shell svc data enable",
            ],
            "background_app": ["adb shell input keyevent 3"],
        }
        return dispatch.get(interrupt_type, [])
