"""Build the Ripple cord set: cord ends, toggle and bead.

Run with FreeCAD 1.0:  freecadcmd scripts/build_ripple.py
Writes an FCStd and STL per part. STLs are already in print position.
Change the numbers in PARTS and run again. All sizes are in millimetres.
"""
import math
import os

import FreeCAD as App
import MeshPart
import Part

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = App.Vector

# rings: number of rings, pitch: ring spacing, radius: at a crest, depth: crest to trough
PARTS = {
    # Knot sits in the pocket; the cord leaves through the bore.
    "cord-end/cord-end-ripple-2mm": dict(
        kind="cord_end", rings=3, pitch=6.0, radius=5.8, depth=0.95,
        bore=2.8, pocket=6.2, pocket_depth=8.0),
    "cord-end/cord-end-ripple-3mm": dict(
        kind="cord_end", rings=3, pitch=7.0, radius=7.3, depth=1.1,
        bore=3.8, pocket=8.6, pocket_depth=10.0),
    # Lies on a flat. The hole goes through the thick middle ring.
    "toggle/toggle-ripple-3mm": dict(
        kind="toggle", rings=5, pitch=5.2, radius=5.4, depth=0.9,
        cap=3.6, bore=4.0, flat=1.3),
    "bead/bead-5-ripple-6mm": dict(
        kind="bead", rings=3, pitch=4.8, radius=8.2, depth=0.95, bore=6.3),
}


def spline(points):
    c = Part.BSplineCurve()
    c.interpolate([V(*p) for p in points])
    return c.toShape()


def line(a, b):
    return Part.makeLine(V(*a), V(*b))


def revolve(edges, axis):
    face = Part.Face(Part.Wire(Part.__sortEdges__(edges)))
    solid = Part.Solid(face.revolve(V(0, 0, 0), axis, 360).Shells[0])
    if solid.Volume < 0:
        solid.reverse()
    return solid


def upright(p, inner):
    """Ringed body standing on z=0. inner(top_r) returns the bore outline from top to bottom."""
    length = p["rings"] * p["pitch"]
    foot, top = 1.8, 1.2  # height of the edge rounding at each end

    def r(z):
        v = p["radius"] - p["depth"] * (0.5 + 0.5 * math.cos(2 * math.pi * z / p["pitch"]))
        if z < foot:  # stays near 45 degrees at the bed, so it prints without support
            v -= 0.8 * (1 - z / foot) ** 2
        if z > length - top:
            s = min(1.0, (z - length + top) / top)
            v -= 0.8 * (1 - math.sqrt(max(0.0, 1 - s * s)))
        return v

    n = 14 * p["rings"]
    zs = [(length - top) * i / n for i in range(n + 1)]
    zs += [length - top + top * math.sin(math.radians(a)) for a in range(10, 91, 10)]
    pts = [(r(z), 0, z) for z in zs]
    chain = [pts[-1]] + inner(length) + [pts[0]]
    edges = [spline(pts)] + [line(a, b) for a, b in zip(chain, chain[1:])]
    return revolve(edges, V(0, 0, 1))


def rounded_lip(r, length, size=0.6):
    """Points easing the inside edge of a hole of radius r at the top face."""
    return [(r + size - size * math.sin(math.radians(a)), 0, length - size + size * math.cos(math.radians(a)))
            for a in range(0, 91, 10)]


def cord_end(p):
    b, k = p["bore"] / 2, p["pocket"] / 2

    def inner(length):
        z = length - p["pocket_depth"]
        return rounded_lip(k, length) + [(k, 0, z), (b, 0, z - (k - b)), (b, 0, 0.6), (b + 0.6, 0, 0)]
    return upright(p, inner)


def bead(p):
    b = p["bore"] / 2
    return upright(p, lambda length: rounded_lip(b, length, 1.0) + [(b, 0, 0.8), (b + 0.8, 0, 0)])


def toggle(p):
    crest = (p["rings"] - 1) / 2 * p["pitch"]

    def r(x):
        return p["radius"] - p["depth"] * (0.5 - 0.5 * math.cos(2 * math.pi * x / p["pitch"]))

    n = 14 * (p["rings"] - 1)
    pts = [(x, 0, r(x)) for x in (-crest + 2 * crest * i / n for i in range(n + 1))]
    cap = [(crest + p["cap"] * math.sin(math.radians(a)), 0, p["radius"] * math.cos(math.radians(a)))
           for a in range(10, 90, 10)] + [(crest + p["cap"], 0, 0)]
    pts = [(-x, y, z) for x, y, z in reversed(cap)] + pts + cap
    pts = [(x, y, -z) for x, y, z in pts]  # keeps the seam on the underside, away from the rim
    s = revolve([spline(pts), line(pts[-1], pts[0])], V(1, 0, 0))
    s.translate(V(0, 0, p["radius"] - p["flat"]))
    s = s.common(Part.makeBox(80, 40, 40, V(-40, -20, 0)))
    b, top = p["bore"] / 2, 2 * p["radius"] - p["flat"]
    s = s.cut(Part.makeCylinder(b, 40, V(0, 0, -10)))
    s = s.cut(Part.makeCone(b + 0.6, b, 0.6))
    rim = [e for e in s.Edges if e.BoundBox.ZMin > top - 1.5]
    s = s.makeFillet(0.9, rim)
    return s.Solids[0]


def main():
    for path, p in PARTS.items():
        solid = globals()[p["kind"]](p)
        assert solid.isValid() and len(solid.Solids or [solid]) == 1, path
        folder, name = path.split("/")
        os.makedirs(f"{ROOT}/Notions/{folder}/stl", exist_ok=True)
        doc = App.newDocument("ripple")
        obj = doc.addObject("Part::Feature", name.replace("-", "_"))
        obj.Label, obj.Shape = name, solid
        doc.saveAs(f"{ROOT}/Notions/{folder}/{name}.FCStd")
        mesh = MeshPart.meshFromShape(Shape=solid, LinearDeflection=0.02, AngularDeflection=0.2)
        assert mesh.isSolid() and not mesh.hasSelfIntersections(), path
        mesh.write(f"{ROOT}/Notions/{folder}/stl/{name}.stl")
        b = solid.BoundBox
        print(f"{name}: {b.XLength:.1f} x {b.YLength:.1f} x {b.ZLength:.1f} mm, "
              f"{solid.Volume:.0f} mm3, {mesh.CountFacets} triangles", flush=True)
        App.closeDocument(doc.Name)


main()
