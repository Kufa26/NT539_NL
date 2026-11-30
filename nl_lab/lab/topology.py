"""Create only namespaces owned by this dedicated lab container."""
import json
import subprocess


class Network:
    def __init__(self, config):
        self.config = config
        self.nodes = config["routers"] + config["hosts"]
        self.inventory = {}
        for link in config["links"]:
            for side, other in (("a", "b"), ("b", "a")):
                node, iface, address = link[side]
                peer, peer_iface, _ = link[other]
                self.inventory[(node, iface)] = {
                    "device": node, "ifName": iface, "address": address,
                    "peer_device": peer, "peer_ifName": peer_iface,
                    "mbps": link["mbps"], "delay_ms": link["delay_ms"],
                }

    @staticmethod
    def run(args, check=True, timeout=10):
        result = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError("Command failed: " + " ".join(args) + ": " + (result.stderr or result.stdout).strip())
        return result

    def execute(self, node, *args, **kwargs):
        if node not in self.nodes:
            raise ValueError("Unknown namespace")
        return self.run(["ip", "netns", "exec", "nl-" + node, *map(str, args)], **kwargs)

    def spawn(self, node, args, **kwargs):
        if node not in self.nodes:
            raise ValueError("Unknown namespace")
        return subprocess.Popen(["ip", "netns", "exec", "nl-" + node, *args], **kwargs)

    def setup(self):
        for node in self.nodes:
            self.run(["ip", "netns", "add", "nl-" + node])
            self.execute(node, "ip", "link", "set", "lo", "up")
            self.execute(node, "sysctl", "-qw", "net.ipv4.conf.all.rp_filter=0")
            self.execute(node, "sysctl", "-qw", "net.ipv4.conf.default.rp_filter=0")
            self.execute(node, "sysctl", "-qw", "net.ipv6.conf.all.disable_ipv6=1", check=False)
            self.execute(node, "sysctl", "-qw", "net.ipv6.conf.default.disable_ipv6=1", check=False)
            if node in self.config["routers"]:
                self.execute(node, "sysctl", "-qw", "net.ipv4.ip_forward=1")
        for index, link in enumerate(self.config["links"]):
            left, right = "nlv%da" % index, "nlv%db" % index
            self.run(["ip", "link", "add", left, "type", "veth", "peer", "name", right])
            for original, side in ((left, "a"), (right, "b")):
                node, iface, address = link[side]
                self.run(["ip", "link", "set", original, "netns", "nl-" + node])
                self.execute(node, "ip", "link", "set", original, "name", iface)
                self.execute(node, "ip", "address", "add", address, "dev", iface)
                self.execute(node, "ip", "link", "set", iface, "up")
                self.set_qdisc(node, iface)
        self.routes(backup=False)

    def routes(self, backup=False):
        routes = dict(self.config["routes"])
        if backup:
            routes.update(self.config["backup_routes"])
        for node, entries in routes.items():
            for subnet, gateway, iface in entries:
                self.execute(node, "ip", "route", "replace", subnet, "via", gateway, "dev", iface)

    def set_qdisc(self, node, iface, *, loss=0, delay_ms=None):
        item = self.inventory[(node, iface)]
        delay = item["delay_ms"] if delay_ms is None else delay_ms
        self.execute(node, "tc", "qdisc", "replace", "dev", iface, "root", "handle", "1:",
                     "netem", "limit", "1000", "delay", str(delay) + "ms",
                     "loss", str(loss) + "%", "rate", str(item["mbps"]) + "mbit")

    def reset(self):
        # Restore interfaces first, because route installation needs live next hops.
        errors = []
        for node, iface in self.inventory:
            try:
                self.execute(node, "ip", "link", "set", iface, "up")
                self.set_qdisc(node, iface)
            except Exception as exc:
                errors.append(str(exc))
        try:
            self.routes(backup=False)
        except Exception as exc:
            errors.append(str(exc))
        if errors:
            raise RuntimeError("Lab reset failed: " + "; ".join(errors))

    def links(self, node):
        return json.loads(self.execute(node, "ip", "-j", "-s", "link", "show").stdout)

    def qdiscs(self, node, iface):
        return json.loads(self.execute(node, "tc", "-j", "-s", "qdisc", "show", "dev", iface).stdout)

    def close(self):
        for node in self.nodes:
            self.run(["ip", "netns", "del", "nl-" + node], check=False)
