#!/usr/bin/env bash

# Exit on errors, undefined variables, or failed pipelines.
set -euo pipefail

# Manage the Radxa's network connections for development
# and offline field testing.
case "${1:-}" in
    hotspot)
        # Enable the standalone PacerBot access point.
        sudo nmcli connection up PacerBot ifname wlan0
        ;;
    wifi)
        # Require a saved Wi-Fi connection name.
        if [[ -z "${2:-}" ]]; then
            echo "Usage: $0 wifi <connection-name>"
            exit 1
        fi

        # Switch to the specified Wi-Fi network.
        sudo nmcli connection up id "$2" ifname wlan0
        ;;
    status)
        # Display active network connections.
        nmcli connection show --active
        ;;
    list)
        # Display all saved NetworkManager profiles.
        nmcli connection show
        ;;
    *)
        echo "Usage: $0 {hotspot|wifi|status|list}"
        exit 1
        ;;
esac