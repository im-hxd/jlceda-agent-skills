"""DC simulation adapter. No changes to native pins, spec files or copper."""

from dataclasses import replace
from math import isfinite

from easyboard import sim
from easyboard.design.netclass import net_kind
from easyboard.design.pcb_place import CONNECTOR_PREFIX


class ModelError(ValueError):
    pass


def polarity(symbol):
    roles = {}
    for pin in symbol.get("pins", []):
        name = str(pin.get("pinName", "")).strip().upper()
        if name in {"A", "ANODE", "+", "阳极"}:
            role = "A"
        elif name in {"K", "C", "CATHODE", "-", "阴极"}:
            role = "K"
        else:
            return None
        roles[str(pin["pinNumber"])] = role
    if (
        len(symbol.get("pins", [])) == 2
        and set(roles) == {"1", "2"}
        and set(roles.values()) == {"A", "K"}
    ):
        return roles["1"]
    return None


def model(original, spec, parts, *, symbols=None):
    # Let EasyBoard distinguish indicator diodes from series supply devices.
    result = original(spec, parts, symbols=symbols)
    ids = {p.ref: p.lcsc for p in spec.parts}
    reverse = {}
    notes = []
    for item in result["meta"].get("leds", []):
        ref = item["ref"]
        code = ids[ref]
        first = polarity((symbols or {}).get(code, {}))
        if first is None:
            raise ModelError(f"{ref} 缺少可确认 A/K 的原生符号，请提供同版 --symbols，禁止猜测极性")
        if first == "K":
            reverse[ref + ".1"] = ref + ".2"
            reverse[ref + ".2"] = ref + ".1"
            notes.append(f"{ref} 实际 2=A、1=K，仅仿真副本按阳极、阴极映射。")
    if reverse:
        # Rebuild the driver search too. Swapping a netlist line alone would
        # leave the original high-side/low-side selection inverted.
        nets = {n: [reverse.get(e, e) for e in ends] for n, ends in spec.nets.items()}
        remapped = dict(symbols)
        for code in {ids[e.split(".")[0]] for e in reverse}:
            sym = symbols[code]
            remapped[code] = {
                **sym,
                "pins": [
                    {**pin, "pinNumber": {"1": "2", "2": "1"}[str(pin["pinNumber"])]}
                    for pin in sym["pins"]
                ],
            }
        result = original(replace(spec, nets=nets), parts, symbols=remapped)

    netlist = result["netlist"]
    sources = []
    # Report floating external LED inputs without silently applying their voltage rating.
    connected = spec.pins_by_ref()
    led_nets = {
        net
        for item in result["meta"].get("leds", [])
        for net in connected[item["ref"]].values()
        if not sim.is_ground(net)
    }
    for item in result["meta"].get("resistors", []):
        ends = set(connected[item["ref"]].values())
        if ends & led_nets:
            for n in sorted(ends - led_nets):
                if (
                    net_kind(n, spec.net_props) == "signal"
                    and "simVoltageV" not in spec.net_props.get(n, {})
                    and any(e.upper().startswith(CONNECTOR_PREFIX) for e in spec.nets[n])
                ):
                    notes.append(f"{n} 未施加外部激励。如需测点亮电流，请按工况填写 simVoltageV。")
    for net, props in spec.net_props.items():
        if not {"simVoltageV", "simResistanceOhm"}.intersection(props):
            continue
        pins = spec.nets.get(net, [])
        if (
            net_kind(net, spec.net_props) != "signal"
            or sim.is_ground(net)
            or not any(e.upper().startswith(CONNECTOR_PREFIX) for e in pins)
        ):
            raise ModelError(f"{net} 外部激励限接插件信号网，供电网请用电源树")
        volts = props.get("simVoltageV")
        ohms = props.get("simResistanceOhm", 0.1)
        if not all(type(x) in (float, int) and isfinite(x) for x in (volts, ohms)) or ohms <= 0:
            raise ModelError(f"{net} 请指定有限直流电压和正的源内阻")
        node = next((k for k, v in result["nodes"].items() if v == net), None)
        if not node or len(result["nodes"]) != len({n for n in spec.nets if not sim.is_ground(n)}) + int(
            any(sim.is_ground(n) for n in spec.nets)
        ):
            raise ModelError(f"{net} SPICE 节点映射缺失或冲突")
        src = f"ebx_src_{len(sources)}"
        if node in ("", "0") or src in result["nodes"] or node.startswith("ebx_src_"):
            raise ModelError(f"{net} SPICE 节点名称冲突")
        for line in netlist.lower().splitlines():
            fields = line.split()
            if fields and fields[0].startswith(("v", "rdrv_", "rsrc_")) and node in fields[1:3]:
                raise ModelError(f"{net} 已有驱动，禁止重复激励")
        sources.extend([f"V{src} {src} 0 DC {volts:g}", f"R{src} {src} {node} {ohms:g}"])
        notes.append(f"{net} 外部直流激励 {volts:g} V，源内阻 {ohms:g} Ω。")
    if sources:
        if netlist.count("\n.control\n") != 1:
            raise ModelError("上游仿真格式变化，未注入激励")
        result["netlist"] = netlist.replace("\n.control\n", "\n" + "\n".join(sources) + "\n.control\n")
    result["assumptions"].extend(notes)
    return result


def simulate(original, spec, parts, out_dir, *, symbols=None):
    try:
        return original(spec, parts, out_dir, symbols=symbols)
    except ModelError as exc:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "sim.md").write_text(f"# 未完成仿真\n\n{exc}\n", encoding="utf8")
        return {"ok": False, "error": str(exc), "checks": [], "assumptions": []}


def dc(spec, parts, symbols=None):
    """Limited static estimates from known rails. Do not solve floating networks."""
    from easyboard.design.power import power_tree

    tree = power_tree(spec)
    pins = spec.pins_by_ref()
    rails = tree["rails"]
    volts = {n: 0.0 for n in spec.nets if sim.is_ground(n)}
    volts.update({n: v["voltage"] for n, v in rails.items() if v.get("voltage")})
    sources = {}
    for n, props in spec.net_props.items():
        if "simVoltageV" in props:
            volts[n] = props["simVoltageV"]
            sources[n] = props.get("simResistanceOhm", 0.1)
    result = dict(
        simulated=False,
        estimates=[],
        pending=[],
        assumptions=["额定电源与外部激励，独立支路，LED 固定 Vf，忽略静态电流、温漂与瞬态。"],
    )
    rows, pending = result["estimates"], result["pending"]
    try:
        m = sim.build_model(spec, parts, symbols=symbols)
    except (ValueError, KeyError, TypeError) as exc:
        pending.append("模型未确认 " + str(exc))
        return result
    meta = m["meta"]
    result["assumptions"].extend(m.get("assumptions", []))
    for g in meta.get("regulators", []):
        if g.get("kind") != "ldo":
            pending.append(g["ref"] + " 不适用线性稳压估算")
            continue
        output = rails.get(g["out"], {})
        ma = output.get("typicalMa") or output.get("currentMa")
        if not ma or g["in"] not in volts or g["out"] not in volts:
            pending.append(g["ref"] + " 缺输入输出或负载")
            continue
        delta = volts[g["in"]] - volts[g["out"]]
        if delta < (g.get("dropout") or 0):
            pending.append(g["ref"] + " 压差不足")
            continue
        rows.append(dict(ref=g["ref"], loadMa=ma, dropV=delta, lossW=delta * ma / 1000))
    resistors = {r["ref"]: r["r"] for r in meta.get("resistors", []) if r["r"] > 0}
    ids = {p.ref: p.lcsc for p in spec.parts}
    used = set()
    for led in meta.get("leds", []):
        ref = led["ref"]
        first = polarity((symbols or {}).get(ids[ref], {}))
        pair = [pins[ref].get(k) for k in (("1", "2") if first == "A" else ("2", "1"))]
        unknown = [n for n in pair if n not in volts]
        if (
            not first
            or not led.get("vf")
            or len(unknown) != 1
            or len(spec.nets.get(unknown[0], [])) != 2
        ):
            pending.append(ref + " 极性、Vf 或简单串联支路未确认")
            continue
        mid = unknown[0]
        r = next((r for r in resistors if mid in pins[r].values()), None)
        far = set(pins.get(r, {}).values()) - {mid}
        if len(far) != 1 or not far <= volts.keys():
            pending.append(ref + " 缺已知驱动电压或限流电阻")
            continue
        a, k = [next(iter(far)) if n == mid else n for n in pair]
        vf = min(led["vf"])
        delta = volts[a] - volts[k]
        current = max(0, delta - vf) / (resistors[r] + sources.get(a, 0) + sources.get(k, 0))
        if delta < 0:
            pending.append(ref + " 反偏，核对反向耐压")
        rows.append(
            dict(
                ref=ref,
                resistor=r,
                vfV=vf,
                currentA=current,
                dropV=current * resistors[r],
                resistorW=current**2 * resistors[r],
            )
        )
        used.add(r)
    for r, ohms in resistors.items():
        if r in used:
            continue
        ends = list(pins[r].values())
        if len(ends) != 2 or not all(n in volts for n in ends):
            pending.append(r + " 端电压未知")
            continue
        current = abs(volts[ends[0]] - volts[ends[1]]) / (ohms + sum(sources.get(n, 0) for n in ends))
        rows.append(dict(ref=r, currentA=current, dropV=current * ohms, lossW=current**2 * ohms))
    if not rows:
        pending.append("无可独立估算的支路")
    return result


def run_sim(original, log, report, spec, parts, symbols=None):
    if sim.find_ngspice():
        return original(log, report, spec, parts, symbols=symbols)
    with log.step("simulate") as step:
        result = dc(spec, parts, symbols)
        step.update(
            advisory=True,
            output=result,
            summary=f"无 ngspice，仅直流估算 {len(result['estimates'])} 项，未仿真",
        )
        report["dcEstimate"] = result
