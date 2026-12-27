#!/usr/bin/env python3
"""Overload EkoSim within its limits and measure whether a neighbouring app stays usable.

For a disposable machine only: it exhausts memory and processes, writes to disk, and
freezes and kills EkoSim containers. It refuses to run outside GitHub Actions.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

EKOSIM = ["ekosim-backend", "ekosim-api", "ekosim-frontend", "ekosim-postgres"]
NEIGHBOR = ["neighbor-api", "neighbor-db"]
BASELINE, LOAD, INTERVAL = 300, 900, 5  # platform criterion S6
URL = "http://127.0.0.1:8099/probe"


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=60).stdout.strip()


def inspect(name):
    return json.loads(docker("inspect", name))[0]


def cgroup(name):
    # Read each time: a restarted container keeps its ID but gets a new process.
    return Path(f"/sys/fs/cgroup/system.slice/docker-{inspect(name)['Id']}.scope")


def probe():
    """One write and one read through the neighbour's API and database."""
    started = time.monotonic()
    try:
        request = urllib.request.Request(URL, data=b"{}", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 201
        with urllib.request.urlopen(URL + "?order=id.desc&limit=1", timeout=5) as response:
            assert len(json.load(response)) == 1
        return time.monotonic() - started
    except (OSError, ValueError, AssertionError):
        return None


def sample(seconds):
    results, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        started = time.monotonic()
        results.append(probe())
        time.sleep(max(0, INTERVAL - (time.monotonic() - started)))
    return results


def p95(results):
    good = sorted(value for value in results if value is not None)
    return good[min(len(good) - 1, int(len(good) * 0.95))] if good else None


class Load(threading.Thread):
    """Constant CPU load in every EkoSim container, plus one fault each minute."""

    def __init__(self, seconds):
        super().__init__(daemon=True)
        self.end = time.monotonic() + seconds
        self.events, self.max_pids, self.kills, self.memory_kills = [], 0, 0, 0

    def execute(self, name, command):
        docker("exec", "-d", "-u", "0", name, "sh", "-c", command, check=False)

    def memory(self):
        def killed():
            rows = (line.split() for line in (cgroup("ekosim-backend") / "memory.events").read_text().splitlines())
            return dict(rows)["oom_kill"]
        before = int(killed())
        docker("exec", "-u", "0", "ekosim-backend", "sh", "-c", "timeout 30 tail /dev/zero", check=False)
        self.memory_kills += max(0, int(killed()) - before)

    def processes(self):
        self.execute("ekosim-backend", "i=0; while [ $i -lt 300 ]; do sleep 15 & i=$((i+1)); done; wait")
        for _ in range(10):
            time.sleep(1)
            self.max_pids = max(self.max_pids, int((cgroup("ekosim-backend") / "pids.current").read_text()))

    def disk(self):
        self.execute("ekosim-backend", "for i in 1 2 3; do dd if=/dev/zero of=/tmp/load bs=1M count=512 conv=fsync; done; rm -f /tmp/load")

    def freeze(self):
        docker("pause", "ekosim-api")
        time.sleep(20)
        docker("unpause", "ekosim-api")

    def crash(self):
        subprocess.run(["sudo", "kill", "-9", str(inspect("ekosim-backend")["State"]["Pid"])], check=True)
        self.kills += 1

    def run(self):
        faults, minute = [self.memory, self.processes, self.disk, self.freeze, self.crash], 0
        while time.monotonic() < self.end - 5:
            started = time.monotonic()
            for name in EKOSIM:
                for _ in range(2):
                    self.execute(name, "timeout 55 sh -c 'while :; do :; done'")
            fault = faults[minute % len(faults)]
            try:
                fault()
                self.events.append(fault.__name__)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                self.events.append(f"{fault.__name__} failed: {type(error).__name__}")
            minute += 1
            time.sleep(max(0, min(60 - (time.monotonic() - started), self.end - time.monotonic())))


def ekosim_recovery(limit=180):
    started = time.monotonic()
    while time.monotonic() - started < limit:
        try:
            for path in ("/ready", "/health/simulation"):
                urllib.request.urlopen("http://127.0.0.1:8083" + path, timeout=5).close()
            return round(time.monotonic() - started, 1)
        except OSError:
            time.sleep(2)
    return None


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("Refusing to run outside a disposable GitHub Actions machine")
    # The VM is a shared-core e2-medium. One core is its approximate sustained share.
    for name in EKOSIM + NEIGHBOR:
        docker("update", "--cpuset-cpus", "0", name)
    identity = {name: (inspect(name)["Id"], inspect(name)["State"]["StartedAt"]) for name in NEIGHBOR}
    limits = {name: {key: inspect(name)["HostConfig"][key] for key in ("NanoCpus", "Memory", "PidsLimit")}
              for name in EKOSIM}
    print("Baseline", flush=True)
    baseline = sample(BASELINE)
    print("Load", flush=True)
    load = Load(LOAD)
    load.start()
    loaded = sample(LOAD)
    load.join(timeout=90)
    recovery = ekosim_recovery()
    unchanged = all((inspect(name)["Id"], inspect(name)["State"]["StartedAt"]) == identity[name] for name in NEIGHBOR)
    before, during = p95(baseline), p95(loaded)
    threshold = max(1.0, 2 * before) if before else None
    checks = {
        "neighbour had no failed checks at baseline": None not in baseline,
        "neighbour had no failed checks under load": None not in loaded,
        "neighbour p95 latency within the limit": bool(threshold and during and during <= threshold),
        "neighbour was not restarted": unchanged,
        "every fault was applied": len(load.events) >= 14 and not any("failed" in event for event in load.events),
        "memory limit was enforced": load.memory_kills > 0,
        "process limit was enforced": 0 < load.max_pids <= limits["ekosim-backend"]["PidsLimit"],
        "EkoSim recovered by itself": recovery is not None,
    }
    report = {
        "passed": all(checks.values()), "checks": checks,
        "samples": {"baseline": len(baseline), "load": len(loaded)},
        "failed_samples": {"baseline": baseline.count(None), "load": loaded.count(None)},
        "p95_seconds": {"baseline": before, "load": during, "limit": threshold},
        "slowest_seconds": {"baseline": max(filter(None, baseline), default=None),
                            "load": max(filter(None, loaded), default=None)},
        "ekosim": {"limits": limits, "faults": load.events, "memory_kills": load.memory_kills,
                   "highest_process_count": load.max_pids, "crashes_forced": load.kills,
                   "recovery_seconds": recovery},
    }
    print(json.dumps(report, indent=2))
    Path("isolation-report.json").write_text(json.dumps(report, indent=2) + "\n")
    sys.exit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
