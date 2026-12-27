#!/usr/bin/env python3
"""test_ofp.py - rtlsim as an OpenFlow controller (src/net/openflow.h), without OVS.

    tests/ofp/test_ofp.py [--rtlsim build/rtlsim]

The test is the switch: it connects to rtlsim --ofp, keeps the flow table it
is given and passes frames up, and it sends OVS's messages when it wants to.
The image is an endless loop. A learned host is still known

- after a new connection: rtlsim deletes its flows and installs them again,
  and OVS's notice of the old learn flow's delete comes after that;
- after a move to another port and back, the notices again late;

and no longer once its learn flow really went: its idle timeout has run out,
or someone deleted it. Then its next frame has it learned again.
"""
import argparse, os, socket, struct, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))

HELLO, ECHO_REQUEST, ECHO_REPLY, PACKET_IN, FLOW_REMOVED, FLOW_MOD = 0, 2, 3, 10, 11, 14
ADD = 0						# a FLOW_MOD's command; the others here delete
IDLE_TIMEOUT, DELETE = 0, 2			# a FLOW_REMOVED's reason
IN_PORT = 0x80000004				# its OXM header
LEARN, L2 = 1, 2				# tables (src/fabric/compiler.h)
P, Q = 5, 6					# two front ports, as OpenFlow has them
IMAGE = b"\x00\x40" + b"\x00\x80\xfd"		# the header; nop, sjmp to the nop
failures = 0


def check(cond, msg):
    global failures
    print(("PASS  " if cond else "FAIL  ") + msg)
    failures += not cond


class Switch:
    """The switch's end of an OpenFlow 1.3 connection. flows: (table, priority, match) -> cookie"""

    def __init__(self, path):
        self.flows, self.buf = {}, b""
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(path)
        self.send(HELLO)

    def send(self, kind, body=b""):
        self.sock.sendall(struct.pack("!BBHI", 4, kind, 8 + len(body), 1) + body)

    def sync(self):
        """Take what rtlsim sends, up to its answer to an echo request."""
        self.send(ECHO_REQUEST)
        while True:
            while len(self.buf) < 8 or len(self.buf) < int.from_bytes(self.buf[2:4], "big"):
                got = self.sock.recv(65536)
                if not got:
                    raise RuntimeError("rtlsim closed the connection")
                self.buf += got
            n = int.from_bytes(self.buf[2:4], "big")
            kind, body, self.buf = self.buf[1], self.buf[8:n], self.buf[n:]
            if kind == ECHO_REPLY:
                return
            if kind == FLOW_MOD:
                self.flow_mod(body)

    def flow_mod(self, b):
        table, command, _, _, priority = struct.unpack_from("!BBHHH", b, 16)
        f = table, priority, b[40:40 + int.from_bytes(b[42:44], "big")]
        if command == ADD:
            self.flows[f] = b[:8]
        elif table == 0xff:
            self.flows.clear()
        else:
            self.flows.pop(f, None)

    def frame(self, port, mac):
        """A frame from mac in on a port, as the learn table sends it up. Returns mac's learn flow and its cookie."""
        f = b"\xff" * 6 + mac + b"\x81\x00\x00\x01\x08\x06" + bytes(46)
        self.send(PACKET_IN, struct.pack("!IHBBQHHII4x2x", 0xffffffff, len(f), 0, LEARN, 0, 1, 12, IN_PORT, port) + f)
        self.sync()
        return next((f, c) for f, c in self.flows.items() if f[0] == LEARN and mac in f[2])

    def notice(self, flow_cookie, reason):
        """OVS's notice that a flow went, whatever is in the table by now"""
        (table, priority, match), cookie = flow_cookie
        self.send(FLOW_REMOVED, cookie + struct.pack("!HBBIIHHQQ", priority, reason, table, 0, 0, 300, 0, 0, 0)
                  + match + bytes(-len(match) % 8))
        self.sync()

    def goes(self, flow_cookie, reason):
        """The flow goes, not by rtlsim's doing, and OVS tells"""
        del self.flows[flow_cookie[0]]
        self.notice(flow_cookie, reason)

    def known(self, mac, port):
        """mac has a learn flow for the port, and a flow to it"""
        return (any(f[0] == LEARN and mac in f[2] and struct.pack("!II", IN_PORT, port) in f[2] for f in self.flows)
                and any(f[0] == L2 and mac in f[2] for f in self.flows))


def connect(path):
    """The switch connects, as soon as rtlsim listens."""
    for _ in range(1000):
        try:
            return Switch(path)
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.01)
    raise RuntimeError("rtlsim doesn't listen")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtlsim", default=os.path.join(HERE, "../../build/rtlsim"))
    a = ap.parse_args()
    h1, h2, h3, h4 = (bytes.fromhex(f"0200000000{i:02x}") for i in (1, 2, 3, 4))
    with tempfile.TemporaryDirectory(prefix="rtlsim-ofp-") as d:
        image, path = os.path.join(d, "loop.bin"), os.path.join(d, "ofp.sock")
        with open(image, "wb") as f:
            f.write(IMAGE)
        p = subprocess.Popen([a.rtlsim, "--image", image, "--ofp", path, "--cycles", "0"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            sw = connect(path)
            old = sw.frame(P, h1)
            check(sw.known(h1, P), "a host's first frame: it is learned")

            sw.sock.close()
            sw = connect(path)
            sw.sync()
            check(sw.known(h1, P), "a new connection: its flows are installed again")
            sw.notice(old, DELETE)
            check(sw.known(h1, P), "the old learn flow's delete, told after that: the host is still known")

            there, back = sw.frame(P, h2), sw.frame(Q, h2)
            sw.frame(P, h2)
            sw.notice(there, DELETE)
            sw.notice(back, DELETE)
            check(sw.known(h2, P), "a host that moved to another port and back, the deletes told late: still known")

            sw.goes(sw.frame(P, h3), IDLE_TIMEOUT)
            check(not any(h3 in f[2] for f in sw.flows), "a learn flow's idle timeout: its host is aged out")

            sw.goes(sw.frame(P, h4), DELETE)
            gone = not any(h4 in f[2] for f in sw.flows)
            sw.frame(P, h4)
            check(gone and sw.known(h4, P),
                  "a learn flow deleted by hand: its host is aged out, and learned again from its next frame")
        finally:
            p.terminate()
            p.wait()
    print("test_ofp: " + ("ALL PASS" if not failures else f"{failures} FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
