# Fault and load capture procedure

Run `scenario_netem.sh` from a Linux host with Docker access. Apply a controlled event to one router interface at a time, collect the event metadata, and always clear the qdisc and restore the interface after the run.

```bash
./nl_lab/lab/scenario_netem.sh apply ROUTER_CONTAINER eth1 loss 2%
./nl_lab/lab/scenario_netem.sh apply ROUTER_CONTAINER eth1 delay 100ms
./nl_lab/lab/scenario_netem.sh apply ROUTER_CONTAINER eth1 corrupt 1%
./nl_lab/lab/scenario_netem.sh apply ROUTER_CONTAINER eth1 down
./nl_lab/lab/scenario_netem.sh clear ROUTER_CONTAINER eth1
```

For traffic load, start an iperf3 server inside a host/container on the path and run `iperf3 -c PEER_IP -t 120` from the other endpoint. The current SNMP schema captures interface counters and status. It does not expose netem delay, corruption, or end-to-end packet loss as dedicated metrics. Record each event's UTC start/end, topology endpoints, interface, qdisc parameters, iperf3 command/output, and operator in a sidecar manifest.

Collect a new dataset into a new path, never `nl_lab/runtime/datasetfnl`. Use the lab controller to create a new capture name, for example `python nl_lab/labctl.py capture --name datasetfnl_fault_001 --history 3660`. Check the emitted capture path and manifest before using it. Compute an immutable inventory with `Get-ChildItem -File -Recurse | Get-FileHash -Algorithm SHA256` on Windows or `find PATH -type f -print0 | sort -z | xargs -0 sha256sum` on Linux. Store the inventory and capture manifest beside the new capture.

