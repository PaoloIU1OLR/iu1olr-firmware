# IU1OLR Firmware – Web Flasher

Pagina web per installare i firmware IU1OLR su **M5Stack Cardputer ADV** (ESP32-S3) e **Tab5** (ESP32-P4)
direttamente dal browser, oppure scaricare i `.bin` per **M5Launcher**, M5Burner o esptool.

Sito: `https://paoloiu1olr.github.io/iu1olr-firmware/`

## Come funziona

```
Repository progetto (NanoADV, NanoTab, TABSdr, ...)
   └─ Release vX.Y  con allegato  Nome_vX.Y_merged.bin   ← l'unica cosa che fai tu
                     │
                     ▼   GitHub Action (ogni notte, a mano, o subito con notify-flasher)
iu1olr-firmware
   ├─ scarica l'ultima release di ogni progetto
   ├─ controlla che sia un'immagine completa per il chip giusto
   ├─ crea  *_full.bin      (immagine completa ridotta, offset 0 → web flasher / M5Burner / esptool)
   ├─ crea  *_launcher.bin  (solo app, estratta dall'immagine → M5Launcher da SD)
   ├─ scrive i manifest (Cardputer + Tab5 nello stesso pulsante: decide il chip collegato)
   └─ pubblica su GitHub Pages
```

Oltre alle Release, il flasher legge anche la cartella **`bin/`** di ogni repository di progetto:
i file chiamati `<nome>_vX.Y_merged.bin` (o `_full.bin`) sono presi come versioni pubblicate.
Se la stessa versione c'è sia come Release sia in `bin/`, vince la Release.

Per ogni dispositivo vengono mostrate l'**ultima versione** e la **precedente**
(`keep_versions` in `projects.json`, predefinito 2): la precedente ha i suoi download e un suo pulsante Installa.

Se un progetto non ha né Release né `bin/` (o il download fallisce) viene usata la copia in `seed/`.
Se la copia in `seed/` è più nuova (vedi `seed/versions.json`), viene pubblicata come ultima versione e quella del repository diventa la precedente.

## Prima installazione (una volta sola)

1. Su GitHub crea un repository **pubblico** chiamato `iu1olr-firmware`.
2. Carica tutto il contenuto di questa cartella, **compresa la cartella nascosta `.github`**.
   Se il caricamento dal sito non prende `.github`, crea il file a mano:
   *Add file → Create new file* → nome `.github/workflows/pages.yml` → incolla il contenuto.
3. *Settings → Pages → Build and deployment → Source: **GitHub Actions***.
4. *Actions → "Aggiorna web flasher" → Run workflow*. Dopo 1–2 minuti il sito è online.

## Pubblicare una nuova versione di un firmware

Nel repository del **progetto** (es. NanoTab):

1. *Releases → Draft a new release*
2. Tag: la versione, es. `v0.5`
3. Allega il **.bin completo (merged)** e nel nome metti `merged`, es. `nanoTab_v0.5_merged.bin`
   (quello generato da Arduino come `*.ino.merged.bin`, oppure il tuo `_full.bin`).
   Puoi allegare anche altri file: viene preso il primo che contiene `merged`, `full` o `m5burner`.
4. *Publish release*.

In alternativa basta caricare `nome_vX.Y_merged.bin` nella cartella `bin/` del progetto.

Il flasher si aggiorna da solo **entro la notte**. Per averlo subito:
- *Actions → Run workflow* nel repository `iu1olr-firmware`, oppure
- copia `extras/notify-flasher.yml` in `.github/workflows/` del progetto (istruzioni nel file).

> Il .bin "solo app" **non** va bene come allegato principale: serve l'immagine completa.
> Il .bin per il Launcher viene ricavato in automatico.

## Aggiungere o modificare progetti

Tutto è in `projects.json`: gruppi (un pulsante "Installa" ciascuno), dispositivi, chip, repository, testi IT/EN.
Per un nuovo progetto aggiungi un blocco in `builds` con `id`, `device`, `chip` (`ESP32-S3` o `ESP32-P4`) e `repo`.

## Immagini e testi brevi delle schede

Stanno in `web/media.json`, una voce per ogni gruppo di `projects.json` (stesso `id`); i file sono in `web/img/`.

- `icon` icona, `cover` immagine grande, `shots` le schermate (`src` + didascalia `cap` IT/EN)
- `lead` frase breve, `needs` cosa serve, `warn` avviso sopra il pulsante Installa, `videos` link YouTube
- `src` puo' essere un solo file oppure `{ "it": "...", "en": "..." }` se la schermata cambia con la lingua

Tutto e' facoltativo: un gruppo senza voce in `media.json` si vede come prima, senza immagini.

## Repository privati

Se un giorno un progetto diventa privato, crea un token *fine-grained* con permesso **Contents: Read**
su quel repository e salvalo qui in *Settings → Secrets and variables → Actions* con nome **`FW_TOKEN`**.

## Prova in locale

```
OFFLINE=1 python tools/build_site.py      # usa solo seed/
cd _site && python -m http.server 8000    # poi apri http://localhost:8000 in Chrome
```

Licenza dei firmware: PolyForm Noncommercial – 73 de IU1OLR
