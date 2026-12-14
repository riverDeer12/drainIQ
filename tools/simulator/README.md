# Simulator slanja mjerenja

`drainiq_sim.py` šalje testna mjerenja na `POST /measurements` kao da ih šalje uređaj u šahti i ispisuje koji su se alarmi upalili. Treba samo Python 3.9+ (bez dodatnih paketa).

## Postupak testiranja

1. Pokreni API lokalno (`dotnet run --project drainIQ`, sluša na `http://localhost:5199`).
2. Prijavi se i uzmi token (`POST /auth/login`, vidi `drainIQ/drainIQ.http`).
3. Napravi uređaj (`POST /devices`) i za njega pravila alarma (`POST /alarm-rules`), npr.:
   - `water_level`, usporedba `<`, prag `50` (voda na manje od 50 cm od vrha šahte),
   - `low_battery`, usporedba `<`, prag `20`.
4. Pošalji mjerenja simulatorom:

```bash
# jedno mjerenje
python3 tools/simulator/drainiq_sim.py --device 1 --level 80 --battery 90

# voda raste od 120 cm do 20 cm od vrha u 6 koraka (trebao bi se upaliti water_level)
python3 tools/simulator/drainiq_sim.py --device 1 --scenario rising --start 120 --end 20 --steps 6

# baterija pada s 30 % na 5 % (trebao bi se upaliti low_battery)
python3 tools/simulator/drainiq_sim.py --device 1 --scenario low-battery --battery-start 30 --battery-end 5

# na kraju ispiši otvorene alarme uređaja
python3 tools/simulator/drainiq_sim.py --device 1 --scenario rising --token <JWT> --check-alarms
```

5. Za `device_offline`: napravi pravilo s pragom u minutama, ne šalji ništa dulje od praga i pričekaj da ga `DeviceOfflineCheckService` upali; idućim mjerenjem simulatora alarm se sam zatvara.

## Scenariji

| Scenarij | Što šalje |
|---|---|
| `single` | jedno mjerenje (`--level`, `--battery`) |
| `steady` | `--steps` jednakih mjerenja |
| `rising` | razina od `--start` do `--end` (cm od vrha, manji broj = viša voda) |
| `low-battery` | baterija od `--battery-start` do `--battery-end` |

Ostalo: `--interval` (sekunde između mjerenja, default 1), `--dry-run` (samo ispiše što bi poslao).

## Udaljeni API

Po defaultu simulator šalje **samo na lokalni API**. Za demo ili produkciju treba ručno upisati sve troje: `--url`, `--token` i `--remote`. Bez toga odbija slanje.

Napomena: `POST /measurements` zasad nema autentifikaciju uređaja (vidi komentar u `MeasurementEndpoints.cs`). Prije stvarne produkcije treba ključ po uređaju.
