#!/bin/sh
set -eu

DEVICE_NAME="${DEVICE_NAME:?DEVICE_NAME is required}"
rm -f /run/router-ready
hostname "$DEVICE_NAME"
sysctl -w net.ipv4.ip_forward=1 >/dev/null
sysctl -w net.ipv4.conf.all.rp_filter=0 >/dev/null
sysctl -w net.ipv4.conf.default.rp_filter=0 >/dev/null
for path in /proc/sys/net/ipv4/conf/*/rp_filter; do
  echo 0 > "$path"
done

iface_by_ip() {
  ip -o -4 addr show | awk -v address="$1" '{split($4,a,"/"); if(a[1]==address){split($2,n,"@"); print n[1]}}'
}

oldifs="$IFS"
IFS=';'
for route in ${ROUTES:-}; do
  IFS=','; set -- $route; IFS=';'
  [ "$#" -eq 2 ] || { echo "Invalid route: $route" >&2; exit 2; }
  ip route replace "$1" via "$2"
done
IFS="$oldifs"

IFS=';'
for shaping in ${TC_CONFIG:-}; do
  IFS=','; set -- $shaping; IFS=';'
  [ "$#" -eq 3 ] || { echo "Invalid TC_CONFIG item: $shaping" >&2; exit 2; }
  iface="$(iface_by_ip "$1")"
  [ -n "$iface" ] || { echo "No interface owns local IP $1" >&2; exit 2; }
  echo "[$DEVICE_NAME] $1 -> $iface: $2 Mbit/s, $3 ms"
  tc qdisc replace dev "$iface" root handle 1: netem rate "$2"mbit delay "$3"ms limit 1000
done
IFS="$oldifs"

touch /run/router-ready
exec /usr/sbin/snmpd -f -Lo -C -c /etc/snmp/snmpd.conf
