#!/bin/sh
set -eu

gateway="${ROUTER_GATEWAY:?ROUTER_GATEWAY is required}"
if [ "${HOST_ROLE:-client}" = server ]; then
  ip route replace 10.10.1.0/24 via "$gateway"
  exec iperf3 -s -4
fi
ip route replace 10.10.2.0/24 via "$gateway"
exec sleep infinity
