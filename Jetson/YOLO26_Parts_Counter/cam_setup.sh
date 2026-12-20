#!/usr/bin/env bash
# Lock the Logitech C922 by hand: auto exposure, auto white balance and autofocus all off.
# Usage: ./cam_setup.sh <exposure> <white_balance_K> <focus> [device]
#   values used in the video (daylight, camera ~45 cm above the table): ./cam_setup.sh 30 5000 10
# Control names are for the uvcvideo driver on recent kernels; check yours with: v4l2-ctl -d /dev/video0 -l
set -e
EXP=${1:-30}; WB=${2:-5000}; FOC=${3:-10}; DEV=${4:-/dev/video0}
v4l2-ctl -d "$DEV" -c auto_exposure=1 -c exposure_time_absolute="$EXP"
v4l2-ctl -d "$DEV" -c white_balance_automatic=0 -c white_balance_temperature="$WB"
v4l2-ctl -d "$DEV" -c focus_automatic_continuous=0 -c focus_absolute="$FOC"
v4l2-ctl -d "$DEV" -c brightness=100 -c power_line_frequency=1     # 1 = 50 Hz mains, 2 = 60 Hz
v4l2-ctl -d "$DEV" -l | grep -E "exposure|white_balance|focus|brightness|power_line"
