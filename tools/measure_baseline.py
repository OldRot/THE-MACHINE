"""THE MACHINE temel kaynak ölçümü (stdlib-only, indirme yok).

Kullanım:
  python tools/measure_baseline.py                 # 30 sn, 2 sn aralık
  python tools/measure_baseline.py --minutes 5     # 5 dk boşta ölçüm
  python tools/measure_baseline.py --minutes 5 --out data/baseline.jsonl

THE MACHINE çalışırken çalıştırın; CPU/RAM/VRAM örnekler JSONL'e yazılır
ve özet stdout'a basılır.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def sample_vram():
    """nvidia-smi'dan VRAM/usage okur; yoksa None döner."""
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return None
        line = r.stdout.strip().splitlines()[0]
        name, used, total, util, temp = [x.strip() for x in line.split(",")]
        return {"gpu": name, "vram_used_mb": int(used), "vram_total_mb": int(total),
                "gpu_util_pct": int(util), "temp_c": int(temp)}
    except Exception:
        return None


def sample_ram():
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(st)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return {
            "ram_total_mb": round(st.ullTotalPhys / 1024 / 1024),
            "ram_avail_mb": round(st.ullAvailPhys / 1024 / 1024),
            "ram_used_mb": round((st.ullTotalPhys - st.ullAvailPhys) / 1024 / 1024),
            "ram_load_pct": int(st.dwMemoryLoad),
        }
    except Exception:
        return None


def sample_cpu_pct(interval_s: float):
    """Basit CPU yüzdesi (stdlib-only). typeperf -> PowerShell counter -> wmic."""
    # 1) typeperf (elevated gerekebilir)
    try:
        r = subprocess.run(
            ["typeperf", r"\Processor(_Total)\% Processor Time", "-sc", "1"],
            capture_output=True, text=True, timeout=max(5, int(interval_s) + 5))
        for line in reversed(r.stdout.strip().splitlines()):
            if "," in line and "PDH" not in line.upper() and "processor" not in line.lower():
                val = line.split(",")[-1].strip().strip('"').replace(",", ".")
                return round(float(val), 2)
    except Exception:
        pass
    # 2) PowerShell Get-Counter (elevation gerektirmez)
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Counter '\\Processor(_Total)\\% Processor Time').CounterSamples.CookedValue"],
            capture_output=True, text=True, timeout=10)
        val = r.stdout.strip().replace(",", ".")
        if val:
            return round(float(val), 2)
    except Exception:
        pass
    # 3) wmic fallback
    try:
        r = subprocess.run(["wmic", "cpu", "get", "loadpercentage", "/value"],
                           capture_output=True, text=True, timeout=10)
        for line in r.stdout.splitlines():
            if "LoadPercentage" in line and "=" in line:
                return round(float(line.split("=", 1)[1].strip()), 2)
    except Exception:
        pass
    return None


def sample_top_processes(limit=8):
    """En çok RAM kullanan ilgili süreçler (tasklist CSV, stdlib)."""
    names = {"python.exe", "pythonw.exe", "node.exe", "msedgewebview2.exe",
             "machine.exe", "machine_app.exe", "ollama.exe", "llama-server.exe"}
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10)
        rows = []
        for line in r.stdout.splitlines():
            parts = [p.strip('"') for p in line.split('","')]
            if len(parts) < 5:
                continue
            name, pid, _, _, mem = parts[0], parts[1], parts[2], parts[3], parts[4]
            if name.lower() not in names:
                continue
            mem_kb = int(mem.replace(" K", "").replace(".", "").replace(",", "").strip() or "0")
            rows.append({"name": name, "pid": int(pid), "mem_mb": round(mem_kb / 1024, 1)})
        rows.sort(key=lambda x: x["mem_mb"], reverse=True)
        return rows[:limit]
    except Exception:
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=0.5, help="Ölçüm süresi (dakika)")
    ap.add_argument("--interval", type=float, default=5.0, help="Örnek aralığı (sn)")
    ap.add_argument("--out", default="", help="JSONL çıktı yolu (varsayılan: data/baseline_<ts>.jsonl)")
    args = ap.parse_args()

    duration = max(5.0, args.minutes * 60)
    interval = max(1.0, args.interval)
    out = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "data" / f"baseline_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"[baseline] sure={duration:.0f}s aralik={interval:.0f}s out={out}", flush=True)
    print("[baseline] THE MACHINE calisirken olcun; Ctrl+C ile erken durdurabilirsiniz", flush=True)

    samples = []
    t_end = time.time() + duration
    n = 0
    try:
        while time.time() < t_end:
            n += 1
            row = {
                "t": datetime.now(timezone.utc).isoformat(),
                "cpu_pct": sample_cpu_pct(interval),
                "ram": sample_ram(),
                "vram": sample_vram(),
                "top": sample_top_processes(),
            }
            samples.append(row)
            out.write_text("") if n == 1 and False else None
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            ram = row["ram"] or {}
            vram = row["vram"] or {}
            print(f"[{n}] cpu={row['cpu_pct']}% ram={ram.get('ram_used_mb')}/{ram.get('ram_total_mb')}MB "
                  f"vram={vram.get('vram_used_mb')}/{vram.get('vram_total_mb')}MB gpu={vram.get('gpu_util_pct')}%", flush=True)
            remaining = t_end - time.time()
            if remaining > 0:
                time.sleep(min(interval, remaining))
    except KeyboardInterrupt:
        print("[baseline] erken durduruldu", flush=True)

    # Özet
    cpus = [s["cpu_pct"] for s in samples if isinstance(s.get("cpu_pct"), (int, float))]
    ram_used = [s["ram"]["ram_used_mb"] for s in samples if s.get("ram") and s["ram"].get("ram_used_mb")]
    vram_used = [s["vram"]["vram_used_mb"] for s in samples if s.get("vram") and s["vram"].get("vram_used_mb") is not None]

    def stats(xs):
        if not xs:
            return None
        return {"min": min(xs), "max": max(xs), "avg": round(sum(xs) / len(xs), 2)}

    summary = {"samples": len(samples), "cpu_pct": stats(cpus), "ram_used_mb": stats(ram_used),
               "vram_used_mb": stats(vram_used), "out": str(out)}
    print("[baseline] OZET " + json.dumps(summary, ensure_ascii=False), flush=True)

    # Karar notu
    if vram_used:
        peak = max(vram_used)
        headroom = 6144 - peak
        print(f"[baseline] VRAM tepe={peak}MB, bos_kafa={headroom}MB (6GB kart). "
              f"Whisper+CUA-3B icin ~4500MB rezerv hedefi; 7B ajan yalnizca gorev aninda.", flush=True)


if __name__ == "__main__":
    main()
