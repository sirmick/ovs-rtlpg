#!/usr/bin/env python3
"""test_rldp.py - the chip's loop detection (src/sys/rldp.h), without a firmware.

    tests/rldp/test_rldp.py [--rtlsim build/rtlsim]

The image is an endless loop; the test turns the engine on under rtlsim
--control, through the switch-register SFRs as a firmware would. Switches a
and b are on one board file but for the chip's UUID, as tools/rtlswitch.py
--topo makes them:

- each one's probes carry an ID of its own, the same whenever it starts;
- a's probe coming in on b is a neighbour's: no loop;
- b's own probe coming back is a loop, on the port it left by and the port it
  came in on.
"""
import argparse, json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from rtlsim_ctl import Sim

BOARD = os.path.join(HERE, "../../boards/swgt024_v2_0_unmanaged.json")
RLDP_CTRL, RLDP_ON, RLDP_LOOPED = 0x106c, 0x21, 0x1090	# on and periodic; the looped ports, live
P, Q = 4, 5		# two copper ports, physical
IMAGE = b"\x00\x40" + b"\x00\x80\xfd"		# the header; nop, sjmp to the nop
failures = 0


def check(cond, msg):
    global failures
    print(("PASS  " if cond else "FAIL  ") + msg)
    failures += not cond


def reg_write(sim, addr, val):
    """a switch register, as the firmware writes one (sys/switch_core.h)"""
    for sfr, v in zip((0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7, 0xa0), (*addr.to_bytes(2, "big"), *val.to_bytes(4, "big"), 3)):
        sim.poke(f"s:{sfr:#x}", [v])


def reg(sim, addr):
    return next((int(l.split()[2], 16) for l in sim.block("reg dump") if l.startswith(f"r {addr:04x} ")), 0)


def start(sim):
    """Loop detection on, with a link on P and Q; the probe P sends."""
    sim.link(P)
    sim.link(Q)
    sim.nic_capture()
    reg_write(sim, RLDP_CTRL, RLDP_ON)
    sim.run(10)
    return next((f for _, p, f in sim.nic_read() if p == P and f[12:15] == b"\x88\x99\x23"), bytes(60))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtlsim", default=os.path.join(HERE, "../../build/rtlsim"))
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="rtlsim-rldp-") as d:
        image, boards = os.path.join(d, "loop.bin"), {}
        with open(image, "wb") as f:
            f.write(IMAGE)
        for i, name in enumerate("ab"):
            b = json.load(open(BOARD))
            b["uuid"] = hex(int(b["uuid"], 16) ^ (i << 8))
            boards[name] = os.path.join(d, name + ".json")
            with open(boards[name], "w") as f:
                json.dump(b, f)

        def switch(name):
            return Sim(image, board=boards[name], rtlsim=a.rtlsim, args=["--quiet"])
        with switch("a") as sim:
            pa = start(sim)
        with switch("a") as sim:
            again = start(sim)
        with switch("b") as sim:
            pb = start(sim)
            ida, idb = pa[15:21].hex(), pb[15:21].hex()
            check(any(pa) and any(pb) and ida != idb, f"two switches' probes have IDs of their own: a {ida}, b {idb}")
            check(again == pa, "and a switch started again has the same one")
            sim.nic_inject(P, pa)
            check(reg(sim, RLDP_LOOPED) == 0, f"a's probe in on b's port {P} is no loop (LOOPED {reg(sim, RLDP_LOOPED):#x})")
            sim.nic_inject(Q, pb)
            check(reg(sim, RLDP_LOOPED) == 1 << P | 1 << Q,
                  f"b's own, out of port {P} and back on {Q}, is one on both (LOOPED {reg(sim, RLDP_LOOPED):#x})")
    print("test_rldp: " + ("ALL PASS" if not failures else f"{failures} FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
