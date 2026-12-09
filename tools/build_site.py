#!/usr/bin/env python3
"""
Genera il sito del web flasher IU1OLR in _site/.

Per ogni firmware elencato in projects.json:
  1. cerca l'ultima Release del repository GitHub del progetto e ne scarica
     il .bin completo (merged) - il primo asset che corrisponde a asset_regex;
  2. se non ci sono Release (o il download fallisce) usa la copia in seed/;
  3. controlla che sia davvero un'immagine completa per quel chip;
  4. produce due file:
       <id>_<versione>_full.bin      -> immagine completa, offset 0 (web flasher, M5Burner, esptool)
       <id>_<versione>_launcher.bin  -> solo applicazione (M5Launcher da SD)
  5. scrive un manifest ESP Web Tools per gruppo (Cardputer + Tab5 nello stesso
     manifest: il chip collegato sceglie la build) e data.json per la pagina.

Variabili d'ambiente:
  GH_TOKEN   token GitHub (facoltativo; serve per repository privati e per
             evitare i limiti di richieste dell'API)
  OFFLINE=1  non contatta GitHub, usa solo seed/ (per prove in locale)
"""
import json, os, re, shutil, sys, urllib.request, urllib.error, datetime, hashlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from espimg import check_full_image, extract_app, trim  # noqa: E402

OUT = os.path.join(ROOT, "_site")
SEED = os.path.join(ROOT, "seed")
TOKEN = os.environ.get("GH_TOKEN", "").strip()
OFFLINE = os.environ.get("OFFLINE") == "1"
log_lines = []


def log(msg):
    print(msg)
    log_lines.append(msg)


def gh(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "iu1olr-flasher",
                                               "X-GitHub-Api-Version": "2022-11-28"})
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def from_release(build, default_regex):
    """Ritorna (bytes, versione, data, url_release) oppure None."""
    if OFFLINE:
        return None
    repo = build["repo"]
    try:
        rel = json.loads(gh(f"https://api.github.com/repos/{repo}/releases/latest"))
    except urllib.error.HTTPError as e:
        log(f"  - {repo}: nessuna release disponibile (HTTP {e.code})")
        return None
    except Exception as e:  # rete, timeout...
        log(f"  - {repo}: errore API ({e})")
        return None
    rx = re.compile(build.get("asset_regex") or default_regex)
    assets = [a for a in rel.get("assets", []) if a["name"].lower().endswith(".bin")]
    # prima quelli che corrispondono al nome, poi tutti gli altri .bin (dal più grande)
    ordered = [a for a in assets if rx.search(a["name"])] + \
              sorted([a for a in assets if not rx.search(a["name"])], key=lambda a: -a["size"])
    for a in ordered:
        try:
            data = gh(a["url"], accept="application/octet-stream")
            check_full_image(data, build["chip"])
        except Exception as e:
            log(f"  - {repo}: asset {a['name']} scartato ({e})")
            continue
        ver = rel.get("tag_name") or rel.get("name") or "latest"
        date = (rel.get("published_at") or "")[:10]
        log(f"  - {repo}: release {ver}, asset {a['name']}")
        return data, ver, date, rel.get("html_url")
    log(f"  - {repo}: la release {rel.get('tag_name')} non contiene un .bin completo valido")
    return None


def from_seed(build):
    p = os.path.join(SEED, build["id"] + ".bin")
    if not os.path.exists(p):
        return None
    vers = {}
    vp = os.path.join(SEED, "versions.json")
    if os.path.exists(vp):
        vers = json.load(open(vp))
    info = vers.get(build["id"], {})
    log(f"  - {build['id']}: uso la copia in seed/ ({info.get('version', '?')})")
    return open(p, "rb").read(), info.get("version", "seed"), info.get("date", ""), None


def safe(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_") or "v"


def main():
    cfg = json.load(open(os.path.join(ROOT, "projects.json")))
    default_regex = cfg.get("default_asset_regex", r"(?i)\.bin$")
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "web"), OUT)
    os.makedirs(os.path.join(OUT, "fw"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "manifests"), exist_ok=True)

    data = {"site": cfg["site"], "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "groups": []}
    errors = 0
    for g in cfg["groups"]:
        log(f"[{g['id']}]")
        gout = {k: g[k] for k in ("id", "title", "desc")}
        gout["builds"] = []
        manifest_builds = []
        for b in g["builds"]:
            src = from_release(b, default_regex) or from_seed(b)
            if not src:
                log(f"  ! {b['id']}: nessun firmware trovato (né release né seed) - saltato")
                errors += 1
                continue
            raw, ver, date, rel_url = src
            try:
                parts = check_full_image(raw, b["chip"])
                app = extract_app(raw, parts)
            except Exception as e:
                log(f"  ! {b['id']}: immagine non valida ({e}) - saltato")
                errors += 1
                continue
            full = trim(raw)
            base = f"{b['id']}_{safe(ver)}"
            d = os.path.join(OUT, "fw", b["id"])
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, base + "_full.bin"), "wb").write(full)
            open(os.path.join(d, base + "_launcher.bin"), "wb").write(app)
            manifest_builds.append({"chipFamily": b["chip"],
                                    "parts": [{"path": f"../fw/{b['id']}/{base}_full.bin", "offset": 0}]})
            gout["builds"].append({
                "id": b["id"], "device": b["device"], "chip": b["chip"],
                "name": b.get("name", g["title"]["en"]),
                "version": ver, "date": date,
                "repo": f"https://github.com/{b['repo']}", "release": rel_url,
                "full": f"fw/{b['id']}/{base}_full.bin", "full_size": len(full),
                "launcher": f"fw/{b['id']}/{base}_launcher.bin", "launcher_size": len(app),
                "sha256": hashlib.sha256(app).hexdigest()[:16],
            })
            log(f"  + {b['id']} {ver}: full {len(full)} B, launcher {len(app)} B")
        if not manifest_builds:
            continue
        manifest = {
            "name": g["title"]["en"],
            "version": " / ".join(f"{x['device']} {x['version']}" for x in gout["builds"]),
            "funding_url": cfg["site"].get("paypal"),
            "new_install_prompt_erase": True,
            "builds": manifest_builds,
        }
        json.dump(manifest, open(os.path.join(OUT, "manifests", g["id"] + ".json"), "w"), indent=2)
        gout["manifest"] = f"manifests/{g['id']}.json"
        data["groups"].append(gout)

    json.dump(data, open(os.path.join(OUT, "data.json"), "w"), indent=2, ensure_ascii=False)
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write("### Web flasher IU1OLR\n```\n" + "\n".join(log_lines) + "\n```\n")
    if errors:
        log(f"Completato con {errors} firmware saltati.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
