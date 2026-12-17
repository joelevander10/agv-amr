#!/bin/bash
# Run THIS clone's stack in the foreground instead of amr.service - for a trial folder such as
# ~/agv_wonsor (branch amr-wonsor, WONSOR_TRIAL.md). The normal ~/agv_can stack is stopped first
# and left installed; Ctrl-C ends the trial (orderly: drives disarmed, layers stopped), then
#   sudo systemctl start amr.service
# brings the normal stack back. Maps (~/amr_maps) and settings (~/.amr) are shared.
# Do not press Restart on the web page during the trial: it restarts amr.service (~/agv_can).
set -eo pipefail
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
if systemctl is-active --quiet amr.service; then
  echo "stopping amr.service (the normal stack) for the trial"
  sudo systemctl stop amr.service
fi
set -a
# shellcheck disable=SC1091
source "$HERE/amr_ws/deploy/amr.env"
set +a
export AMR_WS="$HERE/amr_ws"
echo "running $HERE (AMR_LIDAR_MODEL=${AMR_LIDAR_MODEL:-nanoscan3}) - Ctrl-C to stop, then: sudo systemctl start amr.service"
exec "$HERE/amr_ws/deploy/amr-supervisor.sh"
