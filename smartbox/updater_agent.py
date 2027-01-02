"""updater_agent.py - uppdateringsvakten för Docker (compose + allt-i-ett).

Egen liten container (standardtjänst i compose-filerna) med docker-socket.
Ägaren kan trycka på uppdateringsknappen, och med autouppdatering på
(standard för alla, opt-out i inställningarna, Emil 2027-01-01) hämtar
vakten själv nya bilder i lugnt nattfönster 02-05. Provet armeras i
/data/update_trial.json (smartbox/update_trial.py). Då:

1. Hämtar de nya EnergyWizard-bilderna pinnade på digest. Med
   EW_REQUIRE_SIGNATURE=1 verifieras cosign-signaturen (CI signerar
   nyckellöst via GitHub) före allt annat; går det inte att verifiera
   avbryts provet innan någon container rörts.
2. Sparar de gamla bild-id:na, byter containrarna (samma config, ny bild)
   för hela installationen: motor + webb + app, eller allt-i-ett.
   Databasen, Watchtower och vakten själv rörs aldrig.
3. Provar hälsan tills provtidens slut: containrarna igång, motorns
   healthcheck grön, nya versionens självprov inskrivet, skuggläget
   oförändrat. Krasch (omstartar upprepat eller dör), fel eller tidens
   slut ger återgång till de gamla bilderna automatiskt.

Vägrar starta om Watchtower samtidigt skulle uppdatera samma containrar
(kappkörning) - då säger provet ärligt varför i stället för att gissa.
Styrningens inställningar ligger i /data och rörs aldrig här; skarp
styrning fortsätter med samma läge före och efter, och ett skuggläge som
tyst slagits av ger återgång (update_trial.verdict).
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import time
import urllib.parse

import update_trial

DOCKER_SOCK = os.environ.get("DOCKER_SOCK", "/var/run/docker.sock")
ALLOWED_IMAGES = {
    "ghcr.io/murre87/energywizard",
    "ghcr.io/murre87/energywizard-smartbox",
    "ghcr.io/murre87/energywizard-ewapp",
    "ghcr.io/murre87/energywizard-webdashboard",
}
ALLOWED_SERVICES = {"smartbox", "ewapp", "webdashboard", "energywizard"}
POLL_S = 5


class Docker:
    """Minimal Docker Engine API-klient över unix-socket, inga beroenden."""

    def __init__(self, sock_path=DOCKER_SOCK):
        self.sock_path = sock_path

    def _call(self, method, path, body=None, timeout=120):
        conn = http.client.HTTPConnection("docker", timeout=timeout)
        raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        raw.settimeout(timeout)
        raw.connect(self.sock_path)
        conn.sock = raw
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if payload else {}
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        if resp.status >= 400:
            raise RuntimeError(f"docker {method} {path}: {resp.status}")
        if not data:
            return None
        try:
            return json.loads(data)
        except ValueError:
            return data.decode("utf-8", "replace")

    def containers(self):
        return self._call("GET", "/containers/json?all=1") or []

    def inspect(self, cid):
        return self._call("GET", f"/containers/{cid}/json")

    def pull(self, image_ref):
        q = urllib.parse.urlencode({"fromImage": image_ref})
        return self._call("POST", f"/images/create?{q}", timeout=900)

    def inspect_image(self, ref):
        return self._call("GET", f"/images/{urllib.parse.quote(ref, safe='')}/json")

    def stop(self, cid, timeout=30):
        try:
            self._call("POST", f"/containers/{cid}/stop?t={timeout}", timeout=timeout + 30)
        except RuntimeError:
            pass                       # redan stoppad är okej

    def remove(self, cid):
        self._call("DELETE", f"/containers/{cid}?force=1")

    def create(self, name, body):
        q = urllib.parse.urlencode({"name": name})
        return self._call("POST", f"/containers/create?{q}", body=body)

    def start(self, cid):
        self._call("POST", f"/containers/{cid}/start")

    def rename(self, cid, name):
        q = urllib.parse.urlencode({"name": name})
        self._call("POST", f"/containers/{cid}/rename?{q}")


def _image_repo(ref):
    ref = str(ref or "").split("@")[0]
    return ref.rsplit(":", 1)[0] if ":" in ref.rsplit("/", 1)[-1] else ref


def ew_containers(docker):
    """Hela installationens EW-containrar, aldrig databas/watchtower/vakt."""
    out = []
    for c in docker.containers():
        labels = c.get("Labels") or {}
        service = labels.get("com.docker.compose.service", "")
        name = (c.get("Names") or [""])[0].lstrip("/")
        image = c.get("Image")
        if str(image or "").startswith("sha256:") or "/" not in str(image or ""):
            # Har :latest hämtats på nytt pekar namnet på den nya bilden och listan
            # visar bara ett id för den som kör. Namnet den skapades med finns kvar.
            try:
                image = (docker.inspect(c["Id"]).get("Config") or {}).get("Image") or image
            except Exception:
                pass
        repo = _image_repo(image)
        if repo not in ALLOWED_IMAGES:
            continue
        if service and service not in ALLOWED_SERVICES:
            continue
        if name in ("energywizard-updater",) or service == "updater":
            continue
        out.append({"id": c["Id"], "name": name, "service": service or name,
                    "image": image, "repo": repo,
                    "labels": labels, "state": c.get("State")})
    return out


def watchtower_conflict(docker, targets):
    """Watchtower som samtidigt uppdaterar samma containrar = kappkörning."""
    if os.environ.get("EW_UPDATE_TRIAL_ALLOW_WATCHTOWER", "").strip().lower() in ("1", "true", "ja", "yes"):
        return False
    labelled = any((t["labels"].get("com.centurylinklabs.watchtower.enable") == "true")
                   for t in targets)
    if not labelled:
        return False
    for c in docker.containers():
        if "watchtower" in str(c.get("Image", "")) and c.get("State") == "running":
            return True
    return False


def verify_signature(image_ref):
    """Cosign nyckellöst: signaturen ska komma från det här repots
    docker-workflow på main. Saknas cosign eller signatur = False."""
    try:
        r = subprocess.run(
            ["cosign", "verify", image_ref,
             "--certificate-identity-regexp",
             r"^https://github\.com/murre87/energywizard/\.github/workflows/docker\.yml@refs/heads/main$",
             "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com"],
            capture_output=True, text=True, timeout=120)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _create_body(info, image_ref):
    cfg = dict(info.get("Config") or {})
    cfg["Image"] = image_ref
    cfg.pop("Hostname", None)
    host = dict(info.get("HostConfig") or {})
    nets = ((info.get("NetworkSettings") or {}).get("Networks") or {})
    body = {"Image": image_ref, "Env": cfg.get("Env"), "Labels": cfg.get("Labels"),
            "ExposedPorts": cfg.get("ExposedPorts"), "Volumes": cfg.get("Volumes"),
            "HostConfig": host, "NetworkingConfig": {"EndpointsConfig": {
                name: {"Aliases": [a for a in (net.get("Aliases") or [])
                                   if a and not a.startswith(info["Id"][:12])]}
                for name, net in nets.items()}}}
    for key in ("Cmd", "Entrypoint", "WorkingDir", "User", "Healthcheck"):
        if cfg.get(key):
            body[key] = cfg[key]
    return {k: v for k, v in body.items() if v is not None}


def recreate(docker, target, image_ref):
    info = docker.inspect(target["id"])
    body = _create_body(info, image_ref)
    docker.stop(target["id"])
    docker.rename(target["id"], target["name"] + "-ew-old")
    try:
        created = docker.create(target["name"], body)
        docker.start(created["Id"])
    except Exception:
        docker.rename(target["id"], target["name"])   # gamla tillbaka direkt
        docker.start(target["id"])
        raise
    return {"old_id": target["id"], "new_id": created["Id"], "name": target["name"]}


def health_of(docker, swapped, trial):
    crash = 0
    running = True
    for s in swapped:
        info = docker.inspect(s["new_id"])
        state = info.get("State") or {}
        crash += int(info.get("RestartCount") or 0)
        if not state.get("Running"):
            running = False
            crash += 1
        health = (state.get("Health") or {}).get("Status")
        if health == "unhealthy":
            crash += 3
    current = update_trial.load() or {}
    self_check = current.get("self_check") or {}
    fresh = bool(self_check.get("t") and time.time() - self_check["t"] < 300)
    return {"version_ok": bool(fresh and self_check.get("version")),
            "http_ok": running, "heartbeat_age_s": 0 if fresh else 9999,
            "crash_count": crash, "shadow_now": self_check.get("shadow_now")}


def run_trial(docker, trial):
    targets = ew_containers(docker)
    if not targets:
        update_trial.transition("failed", "Hittade inga EnergyWizard-containrar att uppdatera.")
        return
    if watchtower_conflict(docker, targets):
        update_trial.transition(
            "failed", "Watchtower uppdaterar samma containrar. Stäng av Watchtower för "
                      "EnergyWizard eller sätt EW_UPDATE_TRIAL_ALLOW_WATCHTOWER=1 medvetet.")
        return
    update_trial.transition("updating", "Hämtar nya bilder")
    require_sig = os.environ.get("EW_REQUIRE_SIGNATURE", "").strip().lower() in ("1", "true", "ja", "yes")
    plan = []
    try:
        for t in targets:
            tag = "latest"
            ref = f"{t['repo']}:{tag}"
            docker.pull(ref)
            img = docker.inspect_image(ref)
            digests = [d for d in (img.get("RepoDigests") or []) if d.startswith(t["repo"] + "@")]
            if not digests:
                raise RuntimeError("digest saknas")
            pinned = digests[0]                      # repo@sha256:... pinnad
            if require_sig and not verify_signature(pinned):
                raise RuntimeError("signaturen kunde inte verifieras")
            old = docker.inspect(t["id"])
            plan.append({**t, "new_ref": pinned, "old_image_id": old.get("Image")})
    except Exception as e:
        update_trial.transition("failed", f"Uppdateringen avbröts innan något byttes: {e}")
        return
    swapped = []
    try:
        for p in plan:
            swapped.append(recreate(docker, p, p["new_ref"]))
    except Exception as e:
        _rollback(docker, plan, swapped, f"Bytet misslyckades: {e}")
        return
    update_trial.transition("proving", "Nya versionen provkörs")
    while True:
        current = update_trial.load() or {}
        if current.get("phase") == "rolling_back":
            _rollback(docker, plan, swapped, current.get("reason") or "Ägaren avbröt")
            return
        h = health_of(docker, swapped, current)
        decision = update_trial.verdict(current, h)
        if decision == "confirm":
            for s in swapped:
                try:
                    docker.remove(s["old_id"])
                except Exception:
                    pass
            update_trial.transition("confirmed", "Nya versionen bevisad frisk")
            return
        if decision == "rollback":
            _rollback(docker, plan, swapped,
                      "Provåtergång" if current.get("drill") else "Nya versionen bevisades inte frisk i tid")
            return
        time.sleep(POLL_S)


def _rollback(docker, plan, swapped, reason):
    update_trial.transition("rolling_back", reason)
    by_name = {p["name"]: p for p in plan}
    ok = True
    for s in swapped:
        try:
            docker.stop(s["new_id"])
            docker.remove(s["new_id"])
            docker.rename(s["old_id"], s["name"])
            docker.start(s["old_id"])
        except Exception:
            ok = False
            try:                               # sista utväg: skapa om från gamla bilden
                p = by_name[s["name"]]
                info = docker.inspect(s["old_id"])
                created = docker.create(s["name"], _create_body(info, p["old_image_id"]))
                docker.start(created["Id"])
                ok = True
            except Exception:
                pass
    update_trial.transition("rolled_back" if ok else "failed",
                            reason if ok else reason + " (återgången blev inte klar - kontrollera containrarna)")



def _env_value(env_list, key):
    for item in env_list or []:
        if str(item).startswith(key + "="):
            return str(item)[len(key) + 1:]
    return ""


def maybe_auto(docker, now=None):
    """Autouppdatering (default på, opt-out): i lugnt fönster hämtar
    vakten själv latest-bilderna. Skiljer sig någon från
    den körande bilden armeras ett prov (trigger=auto) och körs direkt -
    samma hälsoprov och automatiska återgång som knappen. En version som
    redan fallit/rullats tillbaka provas aldrig automatiskt igen.
    Skuggläget sparas i provet och rörs aldrig; skugga före + skarpt
    efter ger återgång. True = prov kördes."""
    now = time.time() if now is None else now
    if not update_trial.auto_active() or not update_trial.quiet_window(now):
        return False
    if str(os.environ.get("EW_CHANNEL", "")).strip().lower() == "stable":
        return False        # latest är dev-kanalen; stable autouppdateras inte härifrån
    trial = update_trial.load()
    if trial and trial.get("phase") in update_trial.ACTIVE_PHASES:
        return False
    targets = ew_containers(docker)
    if not targets or watchtower_conflict(docker, targets):
        return False
    changed, from_version, to_version = False, "", ""
    for t in targets:
        ref = f"{t['repo']}:latest"
        docker.pull(ref)
        img = docker.inspect_image(ref)
        running = docker.inspect(t["id"])
        if not from_version:
            from_version = _env_value((running.get("Config") or {}).get("Env"), "APP_VERSION")
        if img.get("Id") and img.get("Id") != running.get("Image"):
            changed = True
            if not to_version:
                to_version = _env_value((img.get("Config") or {}).get("Env"), "APP_VERSION")
    if not changed:
        return False
    to_version = to_version or "latest"
    if (trial and str(trial.get("to_version")) == to_version
            and trial.get("phase") in ("rolled_back", "failed", "needs_manual_restore")):
        return False
    write_heartbeat(docker, now=now)
    trial, err = update_trial.start(from_version, to_version, trigger="auto", now=now)
    if err or not trial:
        print(f"autouppdatering: {err}", flush=True)
        return False
    print(f"autouppdatering: provar {to_version} (var {from_version or 'okänd'})", flush=True)
    run_trial(docker, trial)
    return True


_DIGEST_CACHE = {}


def heartbeat_containers(docker):
    """Running image + digest per EW container, for the dashboard's
    plug-and-play version check (it has no Docker socket of its own)."""
    out = []
    for t in ew_containers(docker):
        try:
            info = docker.inspect(t["id"])
            image_id = info.get("Image") or ""
            digest = _DIGEST_CACHE.get(image_id)
            if digest is None:
                img = docker.inspect_image(image_id)
                digest = next((d.split("@", 1)[1] for d in (img.get("RepoDigests") or [])
                               if d.startswith(t["repo"] + "@")), "")
                _DIGEST_CACHE[image_id] = digest
            out.append({"service": t["service"], "name": t["name"], "repo": t["repo"],
                        "image": t["image"], "running_digest": digest,
                        "version": _env_value((info.get("Config") or {}).get("Env"), "APP_VERSION")})
        except Exception:
            continue
    return out


def write_heartbeat(docker=None, now=None):
    data = {"t": int(now if now is not None else time.time())}
    if docker is not None:
        try:
            data["containers"] = heartbeat_containers(docker)
        except Exception:
            pass
    update_trial._write(data, update_trial.UPDATER_HEARTBEAT)


def main():
    last_auto_check = 0.0
    while True:
        try:
            write_heartbeat(Docker())
            trial = update_trial.load()
            if trial and trial.get("phase") == "armed" and update_trial.flag_on():
                run_trial(Docker(), trial)
            elif time.time() - last_auto_check >= 900:   # högst var 15:e minut, bara i nattfönstret hämtas något
                last_auto_check = time.time()
                maybe_auto(Docker())
        except Exception as e:
            print(f"uppdateringsvakten: {e}", flush=True)
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
