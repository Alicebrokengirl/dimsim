"""Generate, run and export the reproducible DYM OpenFOAM Foundation 14 cases."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import subprocess

from model import CASES, ROOT, RESULTS, air_at, grid, read_config, scene, signature


def number(value):
    return f"{value:.10g}"


def vector(values):
    return "(" + " ".join(map(number, values)) + ")"


def foam(path, contents, cls="dictionary"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"FoamFile {{ version 2.0; format ascii; class {cls}; object {path.name}; }}\n" + contents,
                    encoding="ascii")


# Faces have outward winding. xyz positions in each hexahedron follow blockMesh convention.
FACES = ((0, 4, 7, 3), (1, 2, 6, 5), (0, 1, 5, 4), (3, 7, 6, 2), (0, 3, 2, 1), (4, 5, 6, 7))
CORNERS = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))


def make_mesh(cfg, geom, dx):
    a = cfg["exhaust"]["port_width"]/2
    z = cfg["exhaust"]["port_z"]
    yc = geom["port_y"]
    extras = [(0.7, 5.5), (yc-a, yc+a), (z-a, z+a, 1.5)]
    axes = [sorted(set((*cfg["domain"][i], *cfg["building"][i], *geom["box"][i], *extras[i])))
            for i in range(3)]
    patches = {name: [] for name in ("windIn", "windOut", "sideLo", "sideHi", "ground", "top", "walls", "exhaust")}
    shape = [len(k)-1 for k in axes]
    cell_sizes = [[max(1, math.ceil((b-a)/dx)) for a, b in zip(k, k[1:])] for k in axes]
    fluid = {ijk for ijk in itertools.product(*(range(n) for n in shape))
             if air_at([(axis[k]+axis[k+1])/2 for axis, k in zip(axes, ijk)], geom, cfg)}
    vertices, blocks, cells = {}, [], 0
    open_ends = ("windIn", "windOut") if geom["wind_sign"] > 0 else ("windOut", "windIn")
    outer = (*open_ends, "sideLo", "sideHi", "ground", "top")
    for ijk in sorted(fluid):
        vertices_idx = []
        for offset in CORNERS:
            key = tuple(k+d for k, d in zip(ijk, offset))
            vertices_idx.append(vertices.setdefault(key, len(vertices)))
        counts = [axis[k] for axis, k in zip(cell_sizes, ijk)]
        cells += math.prod(counts)
        blocks.append(f"hex {vector(vertices_idx)} {vector(counts)} simpleGrading (1 1 1)")
        for f, indices in enumerate(FACES):
            axis, side = divmod(f, 2)
            other = list(ijk)
            other[axis] += 1 if side else -1
            if tuple(other) in fluid:
                continue
            if not 0 <= other[axis] < shape[axis]:
                patch = outer[f]
            elif (axis == 0 and abs(axes[0][ijk[0]+side]-geom["port_x"]) < 1e-9
                  and axes[1][ijk[1]] == yc-a and axes[1][ijk[1]+1] == yc+a
                  and axes[2][ijk[2]] == z-a and axes[2][ijk[2]+1] == z+a):
                patch = "exhaust" if geom["on"] else "walls"
            else:
                patch = "walls"
            patches[patch].append(vector(vertices_idx[k] for k in indices))
    if geom["on"]:
        assert len(patches["exhaust"]) == 1, "exhaust patch must have one macro-face"
    patches = {k: v for k, v in patches.items() if v}
    return ("convertToMeters 1;\nvertices (\n" + "\n".join(vector(a[k] for a, k in zip(axes, v)) for v in vertices)
            + "\n);\nblocks (\n" + "\n".join(blocks) + "\n);\nboundary (\n"
            + "\n".join(f"{p} {{type {'wall' if p in ('ground', 'walls') else 'patch'}; faces ( {' '.join(fs)} );}}"
                        for p, fs in patches.items()) + "\n);\n", patches, cells)


def generate(path, cfg, case, dx):
    geom = scene(cfg, case)
    air, exhaust, clock = (cfg[k] for k in ("air", "exhaust", "timing"))
    temp, hot, atm = air["temperature"], exhaust["temperature"], air["pressure"]
    spin, duration, interval = (clock[k] for k in ("spinup", "duration", "sample"))
    warm = exhaust["ramp_seconds"]
    uw = vector((geom["wind_x"], geom["wind_y"], 0))
    ue = vector((geom["exhaust_sign"]*exhaust["flow_m3_s"]/exhaust["port_width"]**2, 0, 0))
    text, patches, cells = make_mesh(cfg, geom, dx)
    foam(path / "system/blockMeshDict", text)
    print(f"{case}: {cells} cells (max spacing {dx} m)", flush=True)

    def fixed(speed): return f"type fixedValue; value uniform {speed};"
    def back(value): return f"type inletOutlet; inletValue uniform {value}; value uniform {value};"
    def ramp(start, stop):
        return f"type uniformFixedValue; uniformValue table ((0 {start}) ({spin} {start}) ({spin+warm} {stop})); value uniform {start};"

    grad = "type zeroGradient;"
    wall_p = f"type fixedFluxPressure; value uniform {atm};"
    wall_nut = "type nutkWallFunction; value uniform 0;"
    ke = 1.5*(0.10*air["wind_speed"])**2
    ep = 0.09**0.75*ke**1.5/0.30
    spec = {
        "U": ("[0 1 -1 0 0 0 0]", uw, fixed(uw), "type pressureInletOutletVelocity; value uniform (0 0 0);",
              "type noSlip;", ramp("(0 0 0)", ue)),
        "p": ("[1 -1 -2 0 0 0 0]", atm, "type calculated; value $internalField;", "type calculated; value $internalField;",
              "type calculated; value $internalField;", "type calculated; value $internalField;"),
        "p_rgh": ("[1 -1 -2 0 0 0 0]", atm, wall_p, fixed(atm), wall_p, wall_p),
        "T": ("[0 0 0 1 0 0 0]", temp, fixed(temp), back(temp), grad, ramp(temp, hot)),
        "k": ("[0 2 -2 0 0 0 0]", ke, fixed(ke), back(ke), f"type kqRWallFunction; value uniform {ke};", fixed(ke)),
        "epsilon": ("[0 2 -3 0 0 0 0]", ep, fixed(ep), back(ep), f"type epsilonWallFunction; value uniform {ep};", fixed(ep)),
        "nut": ("[0 2 -1 0 0 0 0]", 0, "type calculated; value uniform 0;", "type calculated; value uniform 0;",
                wall_nut, "type calculated; value uniform 0;"),
        "alphat": ("[1 -1 -1 0 0 0 0]", 0, "type calculated; value uniform 0;", "type calculated; value uniform 0;",
                   "type compressible::alphatWallFunction; value uniform 0;", "type calculated; value uniform 0;"),
        "tracer": ("[0 0 0 0 0 0 0]", 0, fixed(0), back(0), grad, ramp(0, 1))
    }
    for field, (dims, value, inlet, opened, wall, port) in spec.items():
        crosswind_inlet = "sideLo" if geom["wind_y"] > 0 else "sideHi"
        by_patch = {"windIn": inlet, "walls": wall, "ground": wall, "exhaust": port}
        if abs(geom["wind_y"]) > 1e-9:
            by_patch[crosswind_inlet] = inlet
        bounds = "\n".join(f"{p} {{ {by_patch.get(p, opened)} }}" for p in patches)
        foam(path / "0" / field, f"dimensions {dims};\ninternalField uniform {value};\nboundaryField {{\n{bounds}\n}}\n",
             "volVectorField" if field == "U" else "volScalarField")

    foam(path / "constant/g", "dimensions [0 1 -2 0 0 0 0];\nvalue (0 0 -9.81);\n", "uniformDimensionedVectorField")
    foam(path / "constant/physicalProperties", """
thermoType { type heRhoThermo; mixture pureMixture; transport const;
             thermo hConst; equationOfState perfectGas; specie specie; energy sensibleEnthalpy; }
mixture { specie { molWeight 28.97; } thermodynamics { Cp 1005; hf 0; }
          transport { mu 1.81e-5; Pr 0.71; } }
""")
    foam(path / "constant/momentumTransport", "simulationType RAS;\nRAS { model kEpsilon; turbulence on; }\n")
    foam(path / "constant/thermophysicalTransport", "RAS { model eddyDiffusivity; Prt 0.85; }\n")
    foam(path / "system/fvSchemes", """
ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes {
    default none;
    div(phi,U) Gauss upwind;
    div(phi,h) Gauss upwind;
    div(phi,K) Gauss upwind;
    div(phi,Ekp) Gauss upwind;
    div(phi,k) Gauss upwind;
    div(phi,epsilon) Gauss upwind;
    div(phi,tracer) Gauss upwind;
    div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
wallDist { method meshWave; }
""")
    foam(path / "system/fvSolution", """
solvers {
    "rho.*" { solver diagonal; }
    p_rgh { solver GAMG; smoother GaussSeidel; tolerance 1e-6; relTol 0.03; }
    p_rghFinal { $p_rgh; relTol 0; tolerance 1e-3; }
    U { solver PBiCGStab; preconditioner DILU; tolerance 1e-7; relTol 0.05; }
    "(h|k|epsilon)" { $U; }
    "(U|h|k|epsilon)Final" { $U; relTol 0; }
    tracer { $U; tolerance 1e-11; relTol 0; }
}
PIMPLE { momentumPredictor yes; nOuterCorrectors 1; nCorrectors 2; nNonOrthogonalCorrectors 0; }
""")
    slice_x, slice_y, slice_z = grid(cfg)
    points = [geom["node_a"], geom["node_b"]]
    mask = []
    for z, y, x in itertools.product(slice_z, slice_y, slice_x):
        valid = air_at((x, y, z), geom, cfg)
        mask.append(valid)
        if valid:
            points.append((x, y, z))
    points_foam = "\n".join(vector(p) for p in points)
    schmidt = air["turbulent_schmidt"]
    foam(path / "system/controlDict", f"""
application foamRun;
solver fluid;
startFrom startTime;
startTime 0;
stopAt endTime;
endTime {spin+duration};
deltaT 0.025;
adjustTimeStep yes;
maxCo 0.85;
maxDeltaT {min(0.15, dx/2)};
writeControl adjustableRunTime;
writeInterval {interval};
purgeWrite 1;
writeFormat ascii;
writePrecision 10;
timePrecision 8;
runTimeModifiable false;
functions
{{
    transport
    {{
        type scalarTransport;
        libs ("libsolverFunctionObjects.so");
        field tracer;
        diffusivity viscosity;
        alphal 1;
        alphat {1/schmidt};
        executeControl timeStep;
        executeInterval 1;
        writeControl none;
    }}
    monitors
    {{
        type probes;
        libs ("libsampling.so");
        executeControl none;
        writeControl writeTime;
        fields (tracer);
        interpolationScheme cellPoint;
        includeOutOfBounds false;
        probeLocations
        (
            {points_foam}
        );
    }}
    #include "budget"
}}
""")
    budget = (ROOT / "budget.foam").read_text(encoding="ascii").replace("__SCHMIDT__", number(schmidt))
    (path / "system/budget").write_text(budget, encoding="ascii")
    return mask, cells


def run(path, *command):
    print(f"  {command[0]}", flush=True)
    with (path / f"log.{command[0]}").open("w", encoding="utf-8") as log:
        status = subprocess.run(command, cwd=path, stdout=log, stderr=subprocess.STDOUT).returncode
    if status:
        tail = (path / f"log.{command[0]}").read_text(errors="replace").splitlines()[-34:]
        raise RuntimeError("\n".join(tail))


def export_results(path, out, cfg, case, mask, cells, resolution):
    clock = cfg["timing"]
    start = clock["spinup"]
    expected = list(range(0, clock["duration"]+1, clock["sample"]))
    files = list((path / "postProcessing/monitors").glob("*/tracer"))
    if len(files) != 1:
        raise RuntimeError(f"Expected a single probes output, found {files}")
    frames = []
    for line in files[0].read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        t, *values = map(float, line.split())
        t -= start
        if t < -1e-6:
            continue
        if len(values) != 2 + sum(mask) or not all(math.isfinite(x) and -1e-7 <= x <= 1.000001 for x in values):
            raise ValueError(f"Bad probe values at {t}s ({len(values)} values)")
        a, b, *plane = [max(0, value) for value in values]
        vals = iter(plane)
        frames.append(dict(t=round(t, 6), a=a, b=b,
                           field=[float(f"{next(vals):.6g}") if valid else None for valid in mask]))
    if [f["t"] for f in frames] != expected:
        raise ValueError(f"Missing times: {[f['t'] for f in frames]} vs {expected}")
    budget = []
    influx = outward = prev = 0.0
    for line in (path / "log.foamRun").read_text().splitlines():
        if not line.startswith("DYM_BUDGET "):
            continue
        t, stock, incoming, exits = map(float, line.split()[1:])
        influx += incoming*(t-prev)
        outward += exits*(t-prev)
        prev = t
        if t >= start-1e-6 and any(abs(t-start-q) < 1e-6 for q in expected):
            budget.append(dict(t=round(t-start, 6), inventory=stock, injected=influx, escaped=outward,
                               residual_fraction=(stock+outward-influx)/influx if influx > 1e-12 else None))
    if [b["t"] for b in budget] != expected:
        raise ValueError("Incomplete scalar mass budget")
    x, y, z = grid(cfg)
    data = dict(case=case, config_sha256=signature(cfg), solver="OpenFOAM Foundation 14", cells=cells,
                max_cell_m=resolution, geometry=scene(cfg, case), grid=dict(x=x, y=y, z=z),
                field="unit-normalized passive mass tracer above background", frames=frames, budget=budget)
    out.mkdir(parents=True, exist_ok=True)
    temp = out / f"{case}.json.tmp"
    temp.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    temp.replace(out / f"{case}.json")
    with (out / f"{case}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["seconds_after_switch", "reference_a_normalized_tracer", "entry_b_normalized_tracer"])
        writer.writerows((f["t"], f["a"], f["b"]) for f in frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", choices=CASES + ("all",), default=None)
    parser.add_argument("--dx", type=float, default=0.31)
    parser.add_argument("--work", type=Path, default=Path.home()/"OpenFOAM/dym14")
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--publish", type=Path, help="publish a complete checked export directory without rerunning")
    args = parser.parse_args()
    cases = CASES if not args.cases or "all" in args.cases else args.cases
    cfg = read_config()
    if args.publish:
        from model import load_results
        source = args.publish.resolve()
        batch = load_results(cfg, source)
        if set(batch) != set(CASES) or len({d["max_cell_m"] for d in batch.values()}) != 1:
            parser.error("publish requires all scenarios on the same resolution")
        files = [source/f"{case}.{fmt}" for case in CASES for fmt in ("csv", "json")]
        if not all(file.is_file() for file in files):
            parser.error("the publish directory is missing an export file")
        args.out.mkdir(parents=True, exist_ok=True)
        if source != args.out.resolve():
            for file in files:
                tmp = args.out/(file.name+".tmp")
                shutil.copyfile(file, tmp)
                tmp.replace(args.out/file.name)
        print(f"Published {len(batch)} scenarios to {args.out}")
        return
    if args.dx < 0.09 or args.dx > 0.65:
        parser.error("dx must be between 0.09 and 0.65 m")
    if not args.generate_only and (os.environ.get("WM_PROJECT_VERSION") != "14" or not shutil.which("foamRun")):
        parser.error("First source /opt/openfoam14/etc/bashrc in WSL")
    def solve(case):
        path = (args.work / f"{case}_dx{args.dx:g}").resolve()
        if path.exists():
            if not (path / ".dym-case").is_file():
                raise RuntimeError(f"Case folder is not owned by DYM: {path}")
            shutil.rmtree(path)
        path.mkdir(parents=True)
        (path / ".dym-case").touch()
        mask, cells = generate(path, cfg, case, args.dx)
        if args.generate_only:
            return
        run(path, "blockMesh")
        run(path, "checkMesh")
        if "Mesh OK." not in (path / "log.checkMesh").read_text():
            raise RuntimeError(f"Mesh validation failed: {path / 'log.checkMesh'}")
        cache = (args.work / ".dym-budget-cache").resolve()
        # Concurrent runs use their own compilation directory if no shared build exists.
        if args.jobs == 1 or any(cache.glob("*/platforms/*/lib/*.so")):
            cache.mkdir(parents=True, exist_ok=True)
            (path / "dynamicCode").symlink_to(cache, target_is_directory=True)
        run(path, "foamRun")
        export_results(path, args.out, cfg, case, mask, cells, args.dx)
        print(f"  exported: {args.out / (case + '.json')}", flush=True)
    if not 1 <= args.jobs <= 6:
        parser.error("jobs must be between 1 and 6")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(solve, dict.fromkeys(cases)))


if __name__ == "__main__":
    main()
