#!/usr/bin/env python3
"""test_mkboard.py - tools/mkboard.py on each form RTLPlayground's machine sources have had.

    tests/boards/test_mkboard.py [--rtlsim build/rtlsim] [--rtlpg RTLPLAYGROUND]

One board, the POE_2G040210GSM (two SFP cages and an RTL8238B), written in
each form:

- before 2026-11-23: machine/MACHINE.h, MACHINE.c and MACHINE_init.c;
- after it: an entry in machine/machines.json, and machine/pcb/PCB.c and
  PCB_init.c;
- since 2026-12-01: the same files, with the cages in sds_settings[].

mkboard.py --all drafts the same board from each, and rtlsim takes it. A tree
without machines is an error. With --rtlpg (make test's RTLPG, if it is there)
it drafts every machine of that tree too.
"""
import argparse, glob, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))

IMAGE = b"\x00\x40" + b"\x00\x80\xfd"		# the header; nop, sjmp to the nop
MACHINE, MODEL, PCB = "POE_2G040210GSM", "MokerLink POE-2G040210GSM", "2M_PCB49_V1_1"
PINS = "".join(f"#define {name} {n}\n" for name, n in (
    ("GPIO37", 37), ("GPIO38", 38), ("GPIO39_I2C_SDA4", 39), ("GPIO40_I2C_SCL3_MDC1", 40), ("GPIO41_I2C_SDA3_MDIO1", 41),
    ("GPIO46_I2C_SCL0", 46), ("GPIO47_I2C_SDA0", 47), ("GPIO48_I2C_SCL1", 48), ("GPIO_NA", "0xff")))
CHIPSET = "#define MACHINE_CHIPSET RTL8372\n"
STRUCT = """
__code const struct machine machine = {
	MACHINE_COMMON_SETTING,
	.mac_flash_offset = 0x1FC000,
	// Front ports 1-4 copper, 5 the left cage, 6 the right one
	%s
	.reset_pin = GPIO48_I2C_SCL1,
};
"""
IS_SFP = STRUCT % """.log_to_phys_port = {0, 0, 0, 6, 1, 2, 3, 4, 5},
	.is_sfp = {0, 0, 0, 2, 0, 0, 0, 0, 1},
	.sfp_port[0].pin_detect = GPIO38,
	.sfp_port[0].pin_los = GPIO_NA,
	.sfp_port[0].i2c = I2CBUS( GPIO39_I2C_SDA4, GPIO40_I2C_SCL3_MDC1 ),
	.sfp_port[1].pin_detect = GPIO37,
	.sfp_port[1].pin_los = GPIO_NA,
	.sfp_port[1].i2c = I2CBUS( GPIO41_I2C_SDA3_MDIO1, GPIO40_I2C_SCL3_MDC1 ),"""
SDS_SETTINGS = STRUCT % """.log_to_phys_port = {NOP, NOP, NOP, 6, 1, 2, 3, 4, 5},
	.sds_settings[0].usage = SDS_SFP,
	.sds_settings[0].sds_settings_t.sfp.pin_detect = GPIO37,
	.sds_settings[0].sds_settings_t.sfp.pin_los = GPIO_NA,
	.sds_settings[0].sds_settings_t.sfp.i2c = I2CBUS( GPIO41_I2C_SDA3_MDIO1, GPIO40_I2C_SCL3_MDC1 ),
	.sds_settings[1].usage = SDS_SFP,
	.sds_settings[1].sds_settings_t.sfp.pin_detect = GPIO38,
	.sds_settings[1].sds_settings_t.sfp.pin_los = GPIO_NA,
	.sds_settings[1].sds_settings_t.sfp.i2c = I2CBUS( GPIO39_I2C_SDA4, GPIO40_I2C_SCL3_MDC1 ),"""
INIT = """// Loads the RTL8238B's image
#define PSE_ADDR	0x20
	while (!gpio_pin_test(GPIO46_I2C_SCL0) && --t)
	ack = !gpio_pin_test(GPIO47_I2C_SDA0);
"""
REGISTRY = json.dumps([{"machine": MACHINE, "friendly_name": MODEL, "pcb": PCB}])
FORMS = {
    "machine/MACHINE.h and .c": {f"{MACHINE}.h": f'#define MACHINE_MODEL "{MODEL}"\n{CHIPSET}', f"{MACHINE}.c": IS_SFP,
                                 f"{MACHINE}_init.c": INIT},
    "machines.json, is_sfp": {"machines.json": REGISTRY, f"pcb/{PCB}.c": CHIPSET + IS_SFP, f"pcb/{PCB}_init.c": INIT},
    "machines.json, sds_settings": {"machines.json": REGISTRY, f"pcb/{PCB}.c": CHIPSET + SDS_SETTINGS, f"pcb/{PCB}_init.c": INIT},
}
WANT = {
    "name": "poe_2g040210gsm", "model": MODEL, "chip": "RTL8372", "factory_mac_at": "0x1FC000", "reset_gpio": 48,
    "ports": [{"phys": 4, "front": "1"}, {"phys": 5, "front": "2"}, {"phys": 6, "front": "3"}, {"phys": 7, "front": "4"},
              {"phys": 8, "front": "5", "sfp": {"slot": 1, "detect_gpio": 38, "los_gpio": None, "i2c": [39, 40], "module": None}},
              {"phys": 3, "front": "6", "sfp": {"slot": 2, "detect_gpio": 37, "los_gpio": None, "i2c": [41, 40], "module": None}}],
    "chips": [{"type": "rtl8238b", "i2c": [47, 46], "addr": "0x20"}],
}
failures = 0


def check(cond, msg):
    global failures
    print(("PASS  " if cond else "FAIL  ") + msg)
    failures += not cond


def draft_all(rtlpg, out):
    """mkboard.py --all: how it went, and {file: board}."""
    r = subprocess.run([sys.executable, os.path.join(HERE, "../../tools/mkboard.py"), rtlpg, "--all", "-d", out],
                       capture_output=True, text=True)
    return r, {path: json.load(open(path)) for path in glob.glob(os.path.join(out, "*.json"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtlsim", default=os.path.join(HERE, "../../build/rtlsim"))
    ap.add_argument("--rtlpg")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="rtlsim-boards-") as d:
        image = os.path.join(d, "fw.bin")
        with open(image, "wb") as f:
            f.write(IMAGE)
        for n, (form, files) in enumerate({**FORMS, "no machines": {}}.items()):
            tree, out = os.path.join(d, f"tree{n}"), os.path.join(d, f"boards{n}")
            os.makedirs(os.path.join(tree, "machine/pcb"))
            for name, text in {"../rtl837x_pins.h": PINS, **files}.items():
                with open(os.path.join(tree, "machine", name), "w") as f:
                    f.write(text)
            r, boards = draft_all(tree, out)
            if not files:
                check(r.returncode and "no machines" in r.stderr, "a tree without machines is an error")
                continue
            if r.returncode or len(boards) != 1:
                check(False, f"{form}: no board: {(r.stdout + r.stderr).strip()[-300:]}")
                continue
            (path, got), = boards.items()
            wrong = {k: got.get(k) for k in WANT if got.get(k) != WANT[k]}
            check(not wrong, f"{form}: the board" + (f" has {wrong}" if wrong else ""))
            r = subprocess.run([a.rtlsim, "--image", image, "--cycles", "1000", "--quiet", "--board", path],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True)
            check(r.returncode == 2, f"{form}: rtlsim takes it" + (f": {r.stderr.strip()}" if r.returncode != 2 else ""))
        if a.rtlpg:
            r, boards = draft_all(a.rtlpg, os.path.join(d, "rtlpg"))
            bad = [b["name"] for b in boards.values() if not b["ports"] or any("sfp" in p and not p["sfp"]["i2c"] for p in b["ports"])]
            check(r.returncode == 0 and boards and not bad, f"{a.rtlpg}: {len(boards)} machines, each with its ports, its cages wired"
                  + (f"; {r.stderr.strip()[-300:]}; without: {bad}" if r.returncode or bad else ""))
    print("test_mkboard: " + ("ALL PASS" if not failures else f"{failures} FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
