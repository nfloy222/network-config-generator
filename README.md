# Network Config Generator

Describe a network once in YAML, and this tool generates every router's configuration, an IP address plan, and a cable label list. It validates the description first and refuses to generate anything if it finds a mistake.

Built for the five-router FRRouting leaf-spine eBGP lab in [leaf-spine-ospf-bgp-lab](https://github.com/nfloy222/leaf-spine-ospf-bgp-lab) (2 spines, 3 leaves). The generated configs can be checked with [network-config-audit](https://github.com/nfloy222/network-config-audit).

## What it does
1. **Validates** `fabric.yml`: duplicate AS numbers, duplicate loopbacks, invalid addresses, overlapping LAN networks, links to unknown devices, duplicate links, and a link block that runs out of space.
2. **Allocates addresses.** Point-to-point links are carved in order from the link block (`10.1.0.0/16` into `/30` subnets), and the first device in each link gets the lower address.
3. **Names interfaces** in the order the lab builds them: a leaf's LAN is `eth1`, followed by its links in order.
4. **Renders** one config per device from the Jinja2 template in `templates/frr.conf.j2`.
5. **Writes** `ip-plan.csv` and `cable-labels.csv` (with a color for each cable).

## Files
- `fabric.yml`: the network description (devices, AS numbers, loopbacks, LANs, links)
- `templates/frr.conf.j2`: the router config template
- `generate.py`: the generator
- `sample-output/`: the IP plan and cable labels it produced

## Usage
```
pip install -r requirements.txt
python3 generate.py
```
This writes everything to `out/`: `out/configs/<device>.txt`, `out/ip-plan.csv`, and `out/cable-labels.csv`. Options: `--fabric`, `--templates`, and `--out`.

## Results
- Generated configs for the five-router lab were compared with the configs saved from the running lab using `diff`: **all five were identical**.
- The generated configs also passed all checks in the audit tool.

Sample cable labels (`sample-output/cable-labels.csv`):

| Cable | End A | End B | Color |
|-------|-------|-------|-------|
| C01 | leaf1 eth2 | spine1 eth1 | grey |
| C02 | leaf2 eth2 | spine1 eth2 | grey |
| C03 | leaf3 eth2 | spine1 eth3 | grey |
| C04 | leaf1 eth3 | spine2 eth1 | grey |
| C05 | leaf2 eth3 | spine2 eth2 | grey |
| C06 | leaf3 eth3 | spine2 eth3 | grey |

## Demo: validation catches mistakes
Give leaf3 the same AS number as leaf2, and overlap their LANs:
```
sed -e 's/asn: 65102/asn: 65101/' -e 's#172.16.2.5/24#172.16.1.5/24#' fabric.yml > bad-fabric.yml
python3 generate.py --fabric bad-fabric.yml --out bad-out
```
Output:
```
Validation failed, nothing generated:
  - duplicate asn 65101 on leaf2, leaf3
  - LAN networks overlap: leaf2 172.16.1.0/24 and leaf3 172.16.1.0/24
```
Nothing is written to `bad-out`.

## Limitations
- Generates configs for FRRouting running BGP only.
- One template, for the leaf-spine design in `fabric.yml`.
- Written and tested against a lab, not a production network.

## Tools
Python 3, Jinja2, PyYAML
