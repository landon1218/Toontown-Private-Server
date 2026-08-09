#!/bin/sh
cd "$(dirname "$0")/.."

BASE_CHANNEL_START=401000000
CHANNELS_PER_DISTRICT=1000000
MAX_CHANNELS=999999
STATE_SERVER=4002
MESSAGE_DIRECTOR_IP="127.0.0.1:7199"
EVENT_LOGGER_IP="127.0.0.1:7197"
DISTRICTS_FILE="config/districts.txt"

run_district() {
    DISTRICT_NAME="$1"
    BASE_CHANNEL="$2"
    while true; do
        /usr/local/bin/python3.9 -m toontown.ai.AIStart --base-channel ${BASE_CHANNEL} \
                   --max-channels ${MAX_CHANNELS} --stateserver ${STATE_SERVER} \
                   --messagedirector-ip ${MESSAGE_DIRECTOR_IP} \
                   --eventlogger-ip ${EVENT_LOGGER_IP} --district-name "$DISTRICT_NAME"
    done
}

if [ "$#" -gt 0 ]; then
    run_district "$1" "${2:-$BASE_CHANNEL_START}"
    exit 0
fi

INDEX=0
while IFS= read -r DISTRICT_NAME || [ -n "$DISTRICT_NAME" ]; do
    case "$DISTRICT_NAME" in
        ""|\#*) continue ;;
    esac
    BASE_CHANNEL=$((BASE_CHANNEL_START + INDEX * CHANNELS_PER_DISTRICT))
    run_district "$DISTRICT_NAME" "$BASE_CHANNEL" &
    INDEX=$((INDEX + 1))
done < "$DISTRICTS_FILE"

echo "Started $INDEX district servers from $DISTRICTS_FILE."
wait
