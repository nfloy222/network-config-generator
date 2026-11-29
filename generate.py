#!/usr/bin/env python3
"""Generate router configs, an IP plan, and cable labels from fabric.yml.

Describe the network once in fabric.yml. This script validates it, assigns
point-to-point addresses and interface names, renders one config per device
from a Jinja2 template, and writes an IP plan and cable label list as CSV.
"""
import argparse
import csv
import ipaddress
import os
import sys

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined


def load_fabric(path):
    with open(path) as f:
        return yaml.safe_load(f)


def validate(fabric):
    """Return a list of problems found in the fabric description."""
    errors = []
    devices = fabric["devices"]

    for field in ("asn", "loopback"):
        owners = {}
        for name, dev in devices.items():
            owners.setdefault(str(dev[field]), []).append(name)
        for value, names in owners.items():
            if len(names) > 1:
                errors.append(f"duplicate {field} {value} on {', '.join(names)}")

    lans = {}
    for name, dev in devices.items():
        try:
            ipaddress.ip_address(dev["loopback"])
        except ValueError:
            errors.append(f"{name}: invalid loopback {dev['loopback']}")
        if "lan_ip" in dev:
            try:
                lans[name] = ipaddress.ip_interface(dev["lan_ip"]).network
            except ValueError:
                errors.append(f"{name}: invalid lan_ip {dev['lan_ip']}")

    names = list(lans)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if lans[a].overlaps(lans[b]):
                errors.append(f"LAN networks overlap: {a} {lans[a]} and {b} {lans[b]}")

    seen_links = set()
    for a, b in fabric["links"]:
        for end in (a, b):
            if end not in devices:
                errors.append(f"link ({a}, {b}) uses unknown device {end}")
        if a == b:
            errors.append(f"link connects {a} to itself")
        key = frozenset((a, b))
        if key in seen_links:
            errors.append(f"duplicate link {a} <-> {b}")
        seen_links.add(key)
    return errors


def build(fabric):
    """Assign interfaces and addresses. Returns (per-device data, IP plan rows, cable rows)."""
    devices = fabric["devices"]
    color = fabric.get("cable_color", "grey")
    subnets = ipaddress.ip_network(fabric["link_block"]).subnets(
        new_prefix=fabric["link_prefix"])
    next_if = {name: 1 for name in devices}
    data = {}
    ip_plan = []
    cables = []

    for name, dev in devices.items():
        data[name] = {
            "host": name, "asn": dev["asn"], "loopback": dev["loopback"],
            "interfaces": [], "neighbors": [], "lan_network": None,
        }
        ip_plan.append([name, "lo", f"{dev['loopback']}/32", "", "", "", ""])
        if "lan_ip" in dev:
            iface = ipaddress.ip_interface(dev["lan_ip"])
            ifname = f"eth{next_if[name]}"
            next_if[name] += 1
            data[name]["interfaces"].append({
                "name": ifname, "description": f"{name} -> stub [stub]",
                "address": str(iface)})
            data[name]["lan_network"] = str(iface.network)
            ip_plan.append([name, ifname, str(iface), "stub", "", "", str(iface.network)])

    for n, (a, b) in enumerate(fabric["links"], start=1):
        try:
            subnet = next(subnets)
        except StopIteration:
            sys.exit(f"error: link_block {fabric['link_block']} has no room for link {n}")
        hosts = list(subnet.hosts())
        addr = {a: hosts[0], b: hosts[1]}
        ifname = {}
        for me, peer in ((a, b), (b, a)):
            ifname[me] = f"eth{next_if[me]}"
            next_if[me] += 1
            data[me]["interfaces"].append({
                "name": ifname[me], "description": f"{me} -> {peer} [external]",
                "address": f"{addr[me]}/{subnet.prefixlen}"})
            data[me]["neighbors"].append({
                "name": peer, "ip": str(addr[peer]), "asn": devices[peer]["asn"]})
        for me, peer in ((a, b), (b, a)):
            ip_plan.append([me, ifname[me], f"{addr[me]}/{subnet.prefixlen}",
                            peer, ifname[peer], str(addr[peer]), str(subnet)])
        cables.append([f"C{n:02d}", f"{a} {ifname[a]}", f"{b} {ifname[b]}",
                       f"to {b} {ifname[b]}", f"to {a} {ifname[a]}", color])
    return data, ip_plan, cables


def render(data, template_dir):
    env = Environment(loader=FileSystemLoader(template_dir), trim_blocks=True,
                      lstrip_blocks=True, keep_trailing_newline=True,
                      undefined=StrictUndefined)
    template = env.get_template("frr.conf.j2")
    return {host: template.render(**d) for host, d in data.items()}


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fabric", default="fabric.yml", help="fabric description file")
    parser.add_argument("--templates", default="templates", help="template folder")
    parser.add_argument("--out", default="out", help="output folder")
    args = parser.parse_args()

    fabric = load_fabric(args.fabric)
    errors = validate(fabric)
    if errors:
        print("Validation failed, nothing generated:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    data, ip_plan, cables = build(fabric)
    configs = render(data, args.templates)

    os.makedirs(os.path.join(args.out, "configs"), exist_ok=True)
    for host, text in configs.items():
        with open(os.path.join(args.out, "configs", f"{host}.txt"), "w") as f:
            f.write(text)
    write_csv(os.path.join(args.out, "ip-plan.csv"),
              ["device", "interface", "address", "peer", "peer_interface",
               "peer_address", "subnet"], ip_plan)
    write_csv(os.path.join(args.out, "cable-labels.csv"),
              ["cable", "end_a", "end_b", "label_a", "label_b", "color"], cables)

    print(f"Validated {fabric['name']}: {len(data)} devices, {len(cables)} links.")
    print(f"Wrote {len(configs)} configs, ip-plan.csv, and cable-labels.csv to {args.out}/")


if __name__ == "__main__":
    main()
