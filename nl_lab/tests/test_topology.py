from ipaddress import ip_address, ip_interface, ip_network
import unittest

from lab.common import ROOT, load_json


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.config = load_json(ROOT / "config" / "topology.json")

    def path(self, source, destination, backup=False):
        routes = dict(self.config["routes"])
        if backup:
            routes.update(self.config["backup_routes"])
        current, path = source, [source]
        target = ip_address(destination)
        for _ in range(10):
            next_hop = None
            for link in self.config["links"]:
                for own, peer in ((link["a"], link["b"]), (link["b"], link["a"])):
                    if own[0] == current and target in ip_interface(own[2]).network:
                        next_hop = peer[0]
                        if ip_interface(peer[2]).ip == target:
                            return path + [next_hop]
            if next_hop is None:
                for subnet, gateway, iface in routes[current]:
                    if subnet == "default" or target in ip_network(subnet):
                        for link in self.config["links"]:
                            for own, peer in ((link["a"], link["b"]), (link["b"], link["a"])):
                                if own[:2] == [current, iface] and ip_interface(peer[2]).ip == ip_address(gateway):
                                    next_hop = peer[0]
                        break
            if next_hop is None or next_hop in path:
                self.fail("Invalid static route or routing loop: " + str(path))
            current = next_hop
            path.append(current)
        self.fail("Routing did not reach destination")

    def test_primary_forward_and_return_paths(self):
        self.assertEqual(self.path("H1", "10.10.2.2"), ["H1", "R1", "R2", "R3", "H2"])
        self.assertEqual(self.path("H2", "10.10.1.2"), ["H2", "R3", "R2", "R1", "H1"])

    def test_backup_is_bidirectional_and_uses_r4(self):
        self.assertEqual(self.path("H1", "10.10.2.2", True), ["H1", "R1", "R4", "R3", "H2"])
        self.assertEqual(self.path("H2", "10.10.1.2", True), ["H2", "R3", "R4", "R1", "H1"])


if __name__ == "__main__":
    unittest.main()

