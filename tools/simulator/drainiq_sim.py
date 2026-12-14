#!/usr/bin/env python3
"""
drainIQ – simulator slanja mjerenja

Šalje testna mjerenja na API (POST /measurements) kao da ih šalje uređaj u šahti
i ispisuje koji su se alarmi pri tome upalili. Koristi samo standardnu Python
biblioteku (Python 3.9+).

Po defaultu šalje SAMO na lokalni API (http://localhost:5199). Slanje na demo
ili produkciju moguće je samo uz ručno upisan --url, --token i --remote.

Primjeri:
  python3 tools/simulator/drainiq_sim.py --device 1 --scenario single --level 80 --battery 90
  python3 tools/simulator/drainiq_sim.py --device 1 --scenario rising --start 120 --end 20 --steps 6
  python3 tools/simulator/drainiq_sim.py --device 1 --scenario low-battery --battery-start 30 --battery-end 5
  python3 tools/simulator/drainiq_sim.py --device 1 --scenario rising --token <JWT> --check-alarms
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DEFAULT_URL = "http://localhost:5199"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def is_local(url: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    return host in LOCAL_HOSTS


def http_json(method: str, url: str, body: dict | None = None, token: str | None = None, timeout: float = 15):
    """Vrati (status, json ili tekst). Ne baca iznimku za HTTP greške."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    # Lokalni API zaobilazi eventualni sistemski proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local(url) else urllib.request.build_opener()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        status = e.code
    try:
        return status, json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return status, raw


def interpolate(start: float, end: float, steps: int) -> list[float]:
    if steps <= 1:
        return [end]
    return [round(start + (end - start) * i / (steps - 1), 1) for i in range(steps)]


def build_readings(args) -> list[dict]:
    """Popis mjerenja (bez deviceId) prema scenariju."""
    s = args.scenario
    if s == "single":
        return [{"waterLevelFromTopCm": args.level, "batteryLevelPct": args.battery}]
    if s == "steady":
        return [{"waterLevelFromTopCm": args.level, "batteryLevelPct": args.battery} for _ in range(args.steps)]
    if s == "rising":
        # Razina se mjeri od vrha šahte: voda raste = broj se smanjuje.
        return [{"waterLevelFromTopCm": lvl, "batteryLevelPct": args.battery}
                for lvl in interpolate(args.start, args.end, args.steps)]
    if s == "low-battery":
        return [{"waterLevelFromTopCm": args.level, "batteryLevelPct": int(round(b))}
                for b in interpolate(args.battery_start, args.battery_end, args.steps)]
    raise ValueError(f"Nepoznat scenarij: {s}")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="drainIQ – simulator slanja mjerenja s uređaja")
    p.add_argument("--url", default=DEFAULT_URL, help=f"adresa API-ja (default {DEFAULT_URL})")
    p.add_argument("--device", type=int, required=True, help="DeviceId aktivnog uređaja")
    p.add_argument("--scenario", choices=["single", "steady", "rising", "low-battery"], default="single")
    p.add_argument("--level", type=float, default=100.0, help="razina od vrha šahte u cm (single/steady/low-battery)")
    p.add_argument("--battery", type=int, default=None, help="baterija u %% (0–100), izostavi ako uređaj ne šalje")
    p.add_argument("--start", type=float, default=120.0, help="rising: početna razina od vrha (cm)")
    p.add_argument("--end", type=float, default=20.0, help="rising: završna razina od vrha (cm)")
    p.add_argument("--battery-start", type=float, default=40.0, help="low-battery: početna baterija (%%)")
    p.add_argument("--battery-end", type=float, default=5.0, help="low-battery: završna baterija (%%)")
    p.add_argument("--steps", type=int, default=5, help="broj mjerenja (steady/rising/low-battery)")
    p.add_argument("--interval", type=float, default=1.0, help="sekunde između mjerenja")
    p.add_argument("--token", default=None, help="JWT (za --check-alarms i za udaljeni API)")
    p.add_argument("--check-alarms", action="store_true", help="na kraju dohvati otvorene alarme uređaja (treba --token)")
    p.add_argument("--remote", action="store_true", help="potvrda da se smije slati na API koji nije lokalni")
    p.add_argument("--dry-run", action="store_true", help="samo ispiši što bi se poslalo")
    args = p.parse_args(argv)

    if args.battery is not None and not 0 <= args.battery <= 100:
        p.error("--battery mora biti između 0 i 100")
    if args.steps < 1:
        p.error("--steps mora biti barem 1")
    if not is_local(args.url):
        if not (args.remote and args.token):
            p.error("API nije lokalni: za slanje na demo/produkciju upiši --url, --token i --remote")
    if args.check_alarms and not args.token:
        p.error("--check-alarms treba --token (prijava: POST /auth/login)")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    base = args.url.rstrip("/")
    readings = build_readings(args)
    print(f"API: {base}  uređaj: {args.device}  scenarij: {args.scenario}  mjerenja: {len(readings)}")

    sent, failed, fired = 0, 0, []
    for i, r in enumerate(readings, 1):
        body = {"deviceId": args.device, "sentAt": datetime.now(timezone.utc).isoformat(), **r}
        if body.get("batteryLevelPct") is None:
            body.pop("batteryLevelPct", None)
        if args.dry_run:
            print(f"[{i}] (dry-run) {json.dumps(body)}")
            continue
        status, resp = http_json("POST", f"{base}/measurements", body, token=args.token)
        if status == 201 and isinstance(resp, dict):
            sent += 1
            alarms = resp.get("triggeredAlarms") or []
            fired.extend(alarms)
            m = resp.get("measurement", {})
            print(f"[{i}] OK  id={m.get('measurementId')}  razina={r['waterLevelFromTopCm']} cm"
                  f"  baterija={r.get('batteryLevelPct')}  alarmi={len(alarms)}"
                  + (f"  (pravila: {', '.join(str(a.get('ruleId')) for a in alarms)})" if alarms else ""))
        else:
            failed += 1
            print(f"[{i}] GREŠKA {status}: {resp}")
            if status == 404:
                print("    Uređaj ne postoji ili nije aktivan – provjeri --device.")
                break
        if i < len(readings) and args.interval > 0:
            time.sleep(args.interval)

    if not args.dry_run:
        print(f"\nPoslano: {sent}, neuspjelo: {failed}, upaljenih alarma: {len(fired)}")

    if args.check_alarms and not args.dry_run:
        q = urllib.parse.urlencode({"deviceId": args.device})
        status, resp = http_json("GET", f"{base}/alarms?{q}", token=args.token)
        if status == 200 and isinstance(resp, list):
            open_alarms = [a for a in resp if str(a.get("status", "")).lower() != "resolved"]
            print(f"Otvoreni alarmi za uređaj {args.device}: {len(open_alarms)}")
            for a in open_alarms[:20]:
                print(f"  - {json.dumps(a, ensure_ascii=False)}")
        else:
            print(f"Dohvat alarma nije uspio ({status}): {resp}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
