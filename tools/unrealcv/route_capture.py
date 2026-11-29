"""Optional visual test harness for the UE 5.8 build (PROPOSED, not yet run).

Status: written against the UnrealCV 1.1.2 Python client docs. It has NOT been run,
because no UE 5.8 project exists yet (blocked on D1-D3). It must never be required
for a build to pass (CLAUDE.md section 5, T2).

What it does: flies UnrealCV camera 0 along fixed viewpoints in the greybox corridor,
saves lit frames, so the creator can review looks and so regressions show up as
changed images. Viewpoints use UE units (cm) and degrees.

Usage on the creator's PC, with the game running and the plugin enabled:
    pip install unrealcv
    python tools/unrealcv/route_capture.py --out captures/
"""
import argparse, os, sys

# (name, x, y, z, pitch, yaw, roll) - placeholder points; replace once the UE greybox exists.
VIEWPOINTS = [
    ("intake_wake_room", 350, 420, 160, 0, 90, 0),
    ("corridor_c1_west", 600, 875, 160, 0, 0, 0),
    ("service_squeeze", 1900, 1450, 110, 0, 0, 0),
    ("yard_gate", 7800, 1000, 170, 0, 0, 0),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="captures")
    ap.add_argument("--port", type=int, default=9000)
    a = ap.parse_args()
    from unrealcv import Client
    c = Client(("127.0.0.1", a.port))
    c.connect()
    if not c.isconnected():
        print("UnrealCV server is not running. Start the game with the plugin enabled.")
        return 2
    os.makedirs(a.out, exist_ok=True)
    for name, x, y, z, p, yw, r in VIEWPOINTS:
        c.request(f"vset /camera/0/location {x} {y} {z}")
        c.request(f"vset /camera/0/rotation {p} {yw} {r}")
        png = c.request("vget /camera/0/lit png")
        with open(os.path.join(a.out, name + ".png"), "wb") as f:
            f.write(png)
        print("captured", name)
    c.disconnect()
    return 0

if __name__ == "__main__":
    sys.exit(main())
