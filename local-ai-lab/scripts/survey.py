#!/usr/bin/env python3
"""Look at this computer and say which kind of local model it can run. Reads only; changes nothing."""
import json, os, shutil, subprocess, sys


def run(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def gpus():
    out = run("nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version,power.limit", "--format=csv,noheader,nounits")
    rows = []
    for line in (out or "").splitlines():
        v = [x.strip() for x in line.split(",")]
        if len(v) == 5:
            rows.append({"name": v[0], "vram_gb": round(int(v[1]) / 1024, 1), "used_gb": round(int(v[2]) / 1024, 1),
                         "driver": v[3], "power_limit_w": v[4]})
    return rows


def suggest(card, ram):
    if not card:
        return "No working NVIDIA card found. Install the driver and reboot, or stop here: these scripts need one."
    v = card["vram_gb"]
    if v >= 11.5 and ram >= 58:
        return "Sparse (MoE) model, about 35B with 3B active, 4-bit. We measured this on 12 GB + 64 GB: about 100 tokens a second."
    if v >= 11.5:
        return "Dense model that fits on the card (file about 1 to 1.5 GB under your free video memory). A sparse model needs more RAM."
    if v >= 5.5:
        return "Small dense model (4B to 9B, 4-bit) that fits on the card. We have not measured cards this size."
    return "This card has too little memory for a useful chat model. Expect processor speeds."


def main():
    mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if ":" in l}
    ram, free = round(mem["MemTotal"] / 1048576, 1), round(mem["MemAvailable"] / 1048576, 1)
    disk = shutil.disk_usage(os.path.expanduser("~"))
    cards = gpus()
    images = run("docker", "info", "--format", "{{json .Runtimes}}")
    data = {"gpus": cards, "ram_gb": ram, "ram_available_gb": free, "cpu_threads": os.cpu_count(),
            "disk_free_gb": round(disk.free / 1e9), "docker": bool(images), "docker_nvidia_runtime": "nvidia" in (images or ""),
            "llama_server": shutil.which("llama-server"), "desktop_running": bool(run("pgrep", "-x", "Xorg|gnome-shell|kwin_wayland|plasmashell")),
            "suggestion": suggest(max(cards, key=lambda c: c["vram_gb"], default=None), ram)}
    if "--json" in sys.argv:
        print(json.dumps(data, indent=1)); return
    for c in cards or [None]:
        print("Card        ", f"{c['name']}, {c['vram_gb']} GB ({c['used_gb']} GB in use), driver {c['driver']}, limit {c['power_limit_w']} W" if c else "none found")
    print("Memory      ", f"{ram} GB RAM, {free} GB available now")
    print("Disk        ", f"{data['disk_free_gb']} GB free in your home folder" + ("  (a sparse model needs about 40 GB)" if data["disk_free_gb"] < 60 else ""))
    print("Docker      ", "yes" if data["docker"] else "not found, or not allowed for this user", "| NVIDIA runtime:", "yes" if data["docker_nvidia_runtime"] else "not registered")
    print("llama-server", data["llama_server"] or "not on the PATH")
    if data["desktop_running"]:
        print("Desktop      running. It uses some video memory.")
    print("\nSuggestion  ", data["suggestion"])


if __name__ == "__main__":
    main()
