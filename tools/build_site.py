#!/usr/bin/env python3
"""
Genera il sito del web flasher IU1OLR in _site/.

Per ogni firmware elencato in projects.json:
  1. raccoglie le versioni disponibili nel repository GitHub del progetto:
       - le Release (asset .bin completo, il primo che corrisponde a asset_regex)
       - i file  <nome>_vX.Y_merged.bin  nella cartella bin/ del repository
     e tiene le ultime "keep_versions" (predefinito 2: attuale + precedente);
  2. se non trova nulla (o il download fallisce) usa la copia in seed/; se la copia
     in seed/ e' piu' nuova di quelle del repository, passa davanti a loro;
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


def ver_key(v):
    """Chiave di ordinamento di una versione: v0.4.2 -> (0, 4, 2)."""
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def list_versions(build, default_regex):
    """Versioni disponibili (dalla piu' recente): lista di dict
    {ver, date, url, assets:[(nome, url_api)]}. Release e cartella bin/ insieme."""
    if OFFLINE:
        return []
    repo = build["repo"]
    found = {}
    rx = re.compile(build.get("asset_regex") or default_regex)
    # 1) Release pubblicate
    try:
        rels = json.loads(gh(f"https://api.github.com/repos/{repo}/releases?per_page=20"))
        for rel in rels:
            if rel.get("draft") or rel.get("prerelease"):
                continue
            assets = [a for a in rel.get("assets", []) if a["name"].lower().endswith(".bin")]
            ordered = [a for a in assets if rx.search(a["name"])] + \
                      sorted([a for a in assets if not rx.search(a["name"])], key=lambda a: -a["size"])
            if not ordered:
                continue
            ver = rel.get("tag_name") or rel.get("name") or "latest"
            found[ver] = {"ver": ver, "date": (rel.get("published_at") or "")[:10], "url": rel.get("html_url"),
                          "assets": [(a["name"], a["url"]) for a in ordered], "src": "release"}
    except Exception as e:
        log(f"  - {repo}: release non lette ({e})")
    # 2) cartella bin/ del repository
    bdir = build.get("bin_dir", "bin")
    try:
        items = json.loads(gh(f"https://api.github.com/repos/{repo}/contents/{bdir}"))
        brx = re.compile(r"(?i)_(v\d[\w.]*?)_(merged|full)\.bin$")
        for it in items:
            m = brx.search(it.get("name", ""))
            if it.get("type") != "file" or not m:
                continue
            ver = m.group(1)
            if ver in found:
                continue                                   # la Release ha la precedenza
            date = ""
            try:
                c = json.loads(gh(f"https://api.github.com/repos/{repo}/commits?path={bdir}/{it['name']}&per_page=1"))
                if c:
                    date = c[0]["commit"]["committer"]["date"][:10]
            except Exception:
                pass
            found[ver] = {"ver": ver, "date": date, "url": f"https://github.com/{repo}/tree/main/{bdir}",
                          "assets": [(it["name"], it["url"])], "src": "bin/"}
    except urllib.error.HTTPError as e:
        if e.code != 404:
            log(f"  - {repo}: cartella {bdir}/ non letta (HTTP {e.code})")
    except Exception as e:
        log(f"  - {repo}: cartella {bdir}/ non letta ({e})")
    return sorted(found.values(), key=lambda x: ver_key(x["ver"]), reverse=True)


def from_repo(build, default_regex, keep):
    """Ritorna fino a 'keep' versioni valide: lista di (bytes, versione, data, url)."""
    out = []
    for v in list_versions(build, default_regex):
        for name, url in v["assets"]:
            try:
                data = gh(url, accept="application/octet-stream" if v["src"] == "release" else "application/vnd.github.raw")
                check_full_image(data, build["chip"])
            except Exception as e:
                log(f"  - {build['repo']}: {v['ver']} {name} scartato ({e})")
                continue
            log(f"  - {build['repo']}: {v['ver']} da {v['src']} ({name})")
            out.append((data, v["ver"], v["date"], v["url"]))
            break
        if len(out) >= keep:
            break
    return out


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


def seed_version(build):
    """Versione della copia in seed/, oppure None se non c'e'."""
    vp = os.path.join(SEED, "versions.json")
    if not os.path.exists(vp) or not os.path.exists(os.path.join(SEED, build["id"] + ".bin")):
        return None
    return json.load(open(vp)).get(build["id"], {}).get("version")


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

    keep = int(cfg["site"].get("keep_versions", 2))
    data = {"site": cfg["site"], "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "groups": []}
    errors = 0
    for g in cfg["groups"]:
        log(f"[{g['id']}]")
        gout = {k: g[k] for k in ("id", "title", "desc")}
        gout["builds"] = []
        manifest_builds = []
        for b in g["builds"]:
            srcs = from_repo(b, default_regex, keep)
            sv = seed_version(b)
            if not srcs or (sv and ver_key(sv) > ver_key(srcs[0][1])):   # copia in seed/ piu' nuova: passa davanti
                one = from_seed(b)
                srcs = ([one] if one else []) + srcs
                srcs = srcs[:keep]
            if not srcs:
                log(f"  ! {b['id']}: nessun firmware trovato (né release, né bin/, né seed) - saltato")
                errors += 1
                continue
            entries = []
            for raw, ver, date, rel_url in srcs:
                try:
                    parts = check_full_image(raw, b["chip"])
                    app = extract_app(raw, parts)
                except Exception as e:
                    log(f"  ! {b['id']} {ver}: immagine non valida ({e}) - saltato")
                    continue
                full = trim(raw)
                base = f"{b['id']}_{safe(ver)}"
                d = os.path.join(OUT, "fw", b["id"])
                os.makedirs(d, exist_ok=True)
                open(os.path.join(d, base + "_full.bin"), "wb").write(full)
                if not b.get("full_only"):                        # full_only: va installato intero (ha le sue partizioni)
                    open(os.path.join(d, base + "_launcher.bin"), "wb").write(app)
                e = {"version": ver, "date": date, "release": rel_url,
                     "full": f"fw/{b['id']}/{base}_full.bin", "full_size": len(full),
                     "launcher": f"fw/{b['id']}/{base}_launcher.bin", "launcher_size": len(app),
                     "sha256": hashlib.sha256(app).hexdigest()[:16]}
                if b.get("full_only"):
                    del e["launcher"], e["launcher_size"]
                if entries:                                       # versioni precedenti: manifest proprio
                    mp = f"manifests/{b['id']}_{safe(ver)}.json"
                    json.dump({"name": f"{b.get('name', g['title']['en'])} {ver}", "version": ver,
                               "funding_url": cfg["site"].get("paypal"), "new_install_prompt_erase": True,
                               "builds": [{"chipFamily": b["chip"], "parts": [{"path": f"../{e['full']}", "offset": 0}]}]},
                              open(os.path.join(OUT, mp), "w"), indent=2)
                    e["manifest"] = mp
                entries.append(e)
                log(f"  + {b['id']} {ver}: full {len(full)} B, launcher {len(app)} B")
            if not entries:
                errors += 1
                continue
            cur = entries[0]
            manifest_builds.append({"chipFamily": b["chip"],
                                    "parts": [{"path": f"../{cur['full']}", "offset": 0}]})
            gout["builds"].append({
                "id": b["id"], "device": b["device"], "chip": b["chip"],
                "name": b.get("name", g["title"]["en"]),
                "repo": f"https://github.com/{b['repo']}",
                **cur,
                "previous": entries[1:],
            })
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
