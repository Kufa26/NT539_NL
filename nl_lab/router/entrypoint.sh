#!/bin/sh
set -eu

DEVICE_NAME="${DEVICE_NAME:?DEVICE_NAME is required}"
hostname "$DEVICE_NAME"
sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
sysctl -w net.ipv4.conf.all.rp_filter=0 >/dev/null 2>&1 || true
sysctl -w net.ipv4.conf.default.rp_filter=0 >/dev/null 2>&1 || true

oldifs="$IFS"
IFS=';'
for route in ${ROUTES:-}; do
  IFS=','; set -- $route; IFS=';'
  [ "$#" -eq 3 ] || { echo "Invalid route: $route" >&2; exit 2; }
  ip route replace "$1" via "$2" dev "$3"
done
IFS="$oldifs"

IFS=';'
for shaping in ${TC_CONFIG:-}; do
  IFS=','; set -- $shaping; IFS=';'
  [ "$#" -eq 3 ] || { echo "Invalid TC_CONFIG item: $shaping" >&2; exit 2; }
  tc qdisc replace dev "$1" root handle 1: netem rate "$2"mbit delay "$3"ms limit 1000
done
IFS="$oldifs"

exec /usr/sbin/snmpd -f -Lo -C -c /etc/snmp/snmpd.conf
