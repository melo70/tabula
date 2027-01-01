# Tabula — Guida Utente (Italiano)

Benvenuto in **Tabula**, un browser e client SQLite da terminale veloce e a **zero dipendenze esterne**, realizzato interamente con la standard library Python (`curses` + `sqlite3`). Ispirato all'estetica a pannelli di `btop` e al flusso di editing sicuro di DBeaver, Tabula ti permette di esplorare schemi, interrogare tabelle e revisionare ogni singola `INSERT`, `UPDATE` e `DELETE` prima di confermarla sul disco.

---

## Indice

1. [Requisiti e Avvio Rapido](#1-requisiti-e-avvio-rapido)
2. [Opzioni da Riga di Comando (CLI)](#2-opzioni-da-riga-di-comando-cli)
3. [Panoramica della Dashboard](#3-panoramica-della-dashboard)
4. [Uso dei Singoli Pannelli](#4-uso-dei-singoli-pannelli)
5. [Editing Sicuro (Staging) e Anteprima SQL di Commit](#5-editing-sicuro-staging-e-anteprima-sql-di-commit)
6. [Esportazione dei Dati](#6-esportazione-dei-dati)
7. [Database di Esempio (`examples/sample_store.sqlite`)](#7-database-di-esempio-examplessample_storesqlite)
8. [Tabella Completa dei Keybindings](#8-tabella-completa-dei-keybindings)
9. [Risoluzione dei Problemi](#9-risoluzione-dei-problemi)

---

## 1. Requisiti e Avvio Rapido

- **Python 3.11+** (con moduli built-in `curses` e `sqlite3`).
- **Zero dipendenze runtime**: non richiede alcuna libreria da PyPI; ideale su server minimali, sessioni SSH e container.

### Esecuzione diretta dal sorgente

```bash
PYTHONPATH=src python3 -m tabula percorso/al/database.sqlite
```

### Installazione locale (opzionale)

```bash
pip install -e .
tabula percorso/al/database.sqlite
```

### Provare subito con il Database Demo integrato

Per esplorare tutte le funzionalità senza toccare alcun file reale:

```bash
PYTHONPATH=src python3 -m tabula --demo
```

Verrà creato un database SQLite in memoria con tabelle collegate da chiavi esterne (`users`, `projects`, `tasks`), un indice, una vista (`open_tasks_view`) e un trigger.

---

## 2. Opzioni da Riga di Comando (CLI)

```text
python3 -m tabula [db_path] [opzioni]
```

| Opzione | Breve | Default | Descrizione |
|---|---|---|---|
| `db_path` | — | `:memory:` | Percorso al file SQLite, URI SQLite (`file:...`), oppure `:memory:`. |
| `--read-only` | `-r` | `False` | Apre il file in sola lettura (`?mode=ro`) e attiva `PRAGMA query_only = ON`. Blocca ogni scrittura e DDL. |
| `--theme NAME` | `-t` | `btop_dark` | Seleziona uno dei 23 temi integrati (sovrascrive il file di configurazione). |
| `--list-themes` | — | — | Stampa l'elenco di tutti i 23 temi disponibili ed esce. |
| `--config PATH` | — | `~/.config/tabula/config.json` | Percorso personalizzato per il file JSON delle preferenze utente. |
| `--ascii` | — | `False` | Usa bordi ASCII (`+`, `-`, `|`) al posto dei bordi curvi stile `btop` (`╭ ╮ ╰ ╯`). |
| `--monochrome` | — | `False` | Disabilita i colori `curses` usando solo attributi monocromatici (grassetto, invertito, sottolineato). |
| `--page-size N` | — | `50` | Numero di righe caricate per ogni pagina nella Data Grid. |
| `--timeout SEC` | — | `5.0` | Timeout di attesa su lock SQLite in secondi (`PRAGMA busy_timeout`). |
| `--show-internal` | — | `False` | Mostra gli oggetti interni `sqlite_*` (es. `sqlite_sequence`) nell'albero Schema. |
| `--demo` | — | `False` | Popola un database demo in memoria (utilizzabile solo con `:memory:`). |
| `--version` | — | — | Mostra la versione di Tabula ed esce. |

### Esempi pratici

```bash
# Ispezionare un DB di produzione in massima sicurezza (sola lettura)
PYTHONPATH=src python3 -m tabula /var/lib/app/prod.sqlite --read-only

# Terminale minimale via SSH senza supporto Unicode/colori
PYTHONPATH=src python3 -m tabula app.db --ascii --monochrome

# Aumentare il timeout su database molto contesi e mostrare 100 righe per pagina
PYTHONPATH=src python3 -m tabula app.db --timeout 15 --page-size 100
```

---

## 3. Panoramica della Dashboard

Tabula divide il terminale in una dashboard ad alta densità composta da una barra superiore delle metriche, quattro pannelli logici commutabili e una barra inferiore con i comandi rapidi contestuali:

```mermaid
flowchart TD
    Top["Barra Superiore: TABULA | Path DB | RW/RO | CLEAN / STAGED: N | Versione & Dimensione SQLite"]
    subgraph Body["Area di Lavoro"]
        direction LR
        Left["[1] Schema Tree\nTabelle, Viste, Indici, Trigger"]
        subgraph Right["Area Destra"]
            direction TB
            TopRight["Area Multi-Tab Alto-Destra\n[2] SQL Editor  <->  [4] Inspector"]
            BottomRight["[3] Data Grid\nGriglia Paginata + Evidenziazione Staging"]
        end
    end
    Bottom["Barra Inferiore: Keybindings Contestuali e Notifiche di Stato / Errore"]

    Top --> Body
    Body --> Bottom
```

### Navigazione tra pannelli e modalità Zoom

- Premi **`1`**, **`2`**, **`3`** o **`4`** (in modalità normale) per spostare immediatamente il focus su **Schema**, **SQL**, **Grid** o **Inspector**.
- Premi **`Tab`** / **`Shift-Tab`** per ciclare i pannelli in avanti o indietro.
- Premi **`z`** per attivare lo **Zoom** sul pannello attivo (massimizzandolo su tutta l'area di lavoro); ripremi **`z`** per tornare allo split normale.
- Se il terminale viene ridimensionato sotto la soglia minima leggibile (`60x18`), Tabula mostra un avviso pulito senza mai andare in crash.

---

## 4. Uso dei Singoli Pannelli

### `[1]` Schema Tree (Albero Oggetti)

Mostra tutti gli oggetti letti da `sqlite_master` divisi in quattro categorie richiudibili (**Tables**, **Views**, **Indexes**, **Triggers**), indicando il conteggio righe accanto a tabelle e viste.

- **`j` / `k`** oppure **`Su` / `Giù`**: sposta la selezione.
- **`Enter`**:
  - Su una **tabella** o **vista**: carica i dati in `[3] Grid` e i metadati in `[4] Inspector`.
  - Su un **indice** o **trigger**: apre direttamente il DDL in `[4] Inspector`.
  - Su una **categoria**: apre o chiude il ramo.
- **`Spazio`**, **`h`** (chiudi), **`l`** (espandi): gestisce l'espansione delle categorie.
- **`i`**: mostra/nasconde gli oggetti interni `sqlite_*`.
- **`r`**: ricarica schema e dati dal database.

### `[2]` Editor SQL Multi-Tab (Modalità Standard Notepad++ & Modalità Vim)

Un vero editor multi-scheda per scrivere, formattare ed eseguire query SQLite con **due modalità selezionabili dall'utente** e salvate automaticamente in `~/.config/tabula/config.json`:

- **Avvio in NORMAL e switch rapido con `F9`**: la prima volta che entri in `[2] SQL` sei sempre in modalità **NORMAL** (Notepad++). Premi **`F9`** (o `Alt+V`, oppure clicca la pillola **`F9 NORMAL` / `F9 VIM`** in alto a destra) per passare a **VIM**, e ripremi **`F9`** per tornare a **NORMAL** (puoi anche avviare direttamente in Vim con `--vim`).
- **Uscire da `[2] SQL` verso le altre schede da tastiera**:
  - In **Standard (`EDIT`)**: premi **`Esc`** per passare a `NAV` (poi **`1`**, **`3`**, **`4`**, **`Tab`**, **`q`** funzionano subito), oppure premi direttamente **`F6`** (prossima scheda) o **`Alt+1..4`**.
  - In **Vim**: da `INSERT` premi **`Esc`** per tornare in Vim **`NORMAL`**; da `NORMAL` pulito premi di nuovo **`Esc`** per passare a `NAV` (poi **`1`**, **`3`**, **`4`**, **`Tab`**, **`q`** funzionano subito), oppure esci direttamente da `NORMAL` con **`Tab`**, **`F6`**, **`Ctrl+W h/j/k/l`** o **`Alt+1..4`**.
- **Autocompletamento intelligente con `Ctrl+Space` (Parole chiave SQL, Tabelle, Viste e Campi)** *(attivo in entrambe le modalità)*:
  - A inizio istruzione (`sel`, `upd`, `ins`, `del`, `cre`, o buffer vuoto): suggerisce e completa le **parole chiave SQL** (`SELECT`, `INSERT INTO`, `UPDATE`, `DELETE FROM`, `WITH`, `CREATE TABLE`, `PRAGMA`, ecc.).
  - Dopo `FROM`, `JOIN`, `UPDATE`, `INTO`: suggerisce tutte le **tabelle e viste** del database con conteggio righe.
  - Dopo `FROM <tabella> ` o digitando clausole (`fr`, `wh`, `ord`, `gro`, `hav`, `lim`, `lef`, `ORDER b`): propone e completa **clausole e funzioni SQL** (`FROM`, `WHERE`, `ORDER BY`, `GROUP BY`, `HAVING`, `LIMIT`, `LEFT JOIN`, `COUNT(`, ecc.).
  - Dopo `tabella.` o `alias.` (es. `c.` o `customers.`): suggerisce solo i **campi** di quella tabella con tipo e badge `PK`/`NN`.
  - In tutti gli altri contesti (`SELECT`, `WHERE`, `ORDER BY`, ecc.): suggerisce **campi della tabella attiva**, **tabelle/viste** e **parole chiave SQL**, filtrati dal vivo mentre scrivi (`Enter` inserisce, `Ctrl+A` inserisce tutti i campi, `Esc` chiude).
- **Risoluzione campi tabella con `Ctrl+L` (+ espansione `*`)** *(attivo in entrambe le modalità)*:
  - Risolve direttamente i campi della tabella corrente (o di quella referenziata in SQL).
  - **Bonus**: se il cursore si trova su `*` (es. `SELECT *| FROM customers`), `Ctrl+L` espande automaticamente `*` nella lista completa delle colonne (`id, full_name, email, ...`)!
- **Esecuzione con `Ctrl+Enter`** (e alias `F5`, o `:run` in Vim):
  - Tabula abilita automaticamente `modifyOtherKeys` così che `Ctrl+Enter` venga riconosciuto distintamente da `Enter` nei terminali moderni. Se c'è testo selezionato (anche in modalità Vim Visual `v`/`V`) esegue **solo la selezione**, altrimenti l'intero buffer.

#### Modalità Standard (Notepad++)
Non appena focalizzi `[2] SQL`, l'editor è **subito pronto alla scrittura** (`EDIT`), con evidenziazione sintattica SQL, auto-indentazione, bracket matching su `(` / `)`, `INS`/`OVR` (`Insert`), barra `Ln X:Y` e pillole cliccabili (`^D dup`, `^K del`, ecc.):
- **Righe rapide**: **`Ctrl+D`** (Duplica riga corrente o selezione), **`Ctrl+K`** o **`Alt+D`** (Cancella riga corrente), **`Alt+J`** (Unisci riga corrente con la successiva), **`Alt+Su`/`Giù`** (Sposta riga).
- **Selezione e Appunti**: `Shift+Frecce`, `Shift+Home`/`End`, `F8` (ancora manuale), `Ctrl+A` (Seleziona tutto), `Ctrl+C` (Copia), `Ctrl+X` (Taglia), `Ctrl+V` (Incolla).
- **Undo / Redo e Testo**: `Ctrl+Z` / `Ctrl+Y`, `Ctrl+U`/`Alt+U` (minuscolo/MAIUSCOLO), `Ctrl+/` (Commenta/decommenta `-- `), `Tab`/`Shift-Tab` (Indenta/deindenta), `Ctrl+Sinistra`/`Destra` (Salto per parola).
- **Cerca, Sostituisci, Tab e File**: `Ctrl+F` (Trova), `F3` (Trova successivo), `Ctrl+H`/`F4` (Trova e Sostituisci tutto), `Ctrl+G` (Vai alla riga), `Ctrl+S`/`Ctrl+O` (Salva/Apri `.sql`), `Ctrl+N`/`Ctrl+W` (Nuovo/Chiudi tab), `Alt+Sinistra`/`Destra` (Cambia tab), `Alt+P`/`Alt+N` (Cronologia query).

#### Modalità Vim (Modale)
Quando attiva, focalizzare `[2] SQL` entra in **`NORMAL`** mode con supporto completo ai principali comandi Vim:

| Categoria | Comandi supportati |
|---|---|
| **Modalità** | `i` `I` `a` `A` `o` `O` `s` `S` `C` (Insert) · `v` (Visual) · `V` (Visual Line) · `Esc` (torna a Normal) |
| **Movimenti** | `h j k l` · `w b e W B E` · `0` `^` `$` · `gg` `G` `<N>G` · `%` (parentesi) · `f/F/t/T` + `;`/`,` |
| **Contatori & Scroll** | Prefissi numerici (`3j`, `5dd`, `2yy`, `10G`) · `Ctrl+D`/`Ctrl+U` (mezza pagina) · `Ctrl+F`/`Ctrl+B` |
| **Modifica & Righe** | `dd` (elimina riga), `D`, `x`, `X`, `dw`, `cw`, `cc`, `dG`, `dgg`, `yy`/`Y`, `p`/`P` (`yyp` duplica riga!), `r<ch>`, `J`, `>>`/`<<`, `~`, `gcc` |
| **Text Objects** | `diw`, `daw`, `ciw`, `yiw`, `ci'`, `ca'`, `ci"`, `di(`, `da(` (parola, apici, parentesi) |
| **Undo / Redo / Ripeti** | `u` (Undo), `Ctrl+R` (Redo), `.` (ripeti ultima modifica) |
| **Visual Mode** | `d`/`x`, `c`, `y`, `>`/`<`, `u`/`U`/`~`, `gc`, `o`, `Ctrl+Enter` (esegue solo la selezione) |
| **Ricerca** | `/pattern`, `?pattern`, `n` (successivo), `N` (precedente), `*` (parola sotto cursore), `:noh` |
| **Comandi Ex (`:`)** | `:run`, `:w [file]`, `:e <file>`, `:q`, `:qa`, `:tabnew`, `:tabn`, `:tabp`, `:<riga>`, `:%s/old/new/g`, `:s/old/new/g`, `:set std`, `:set vim`, `:theme <nome>` |
| **Pannelli & SQL** | `Tab`/`Shift-Tab`, `Alt+1..4`, `Ctrl+W h/j/k/l/w`, `Ctrl+Space` (completa), `Ctrl+L` (campi), `Ctrl+Enter`/`F5` (esegui) |

### `[3]` Data Grid (Griglia Dati, Risultati Query e Staging)

Visualizza sia le tabelle sia i **risultati di qualunque query eseguita in `[2] SQL`** in una griglia completamente navigabile con **evidenziazione dell'intero record corrente**:

- **Evidenziazione del record corrente**: tutta la riga attiva viene evidenziata con una barra continua e il puntatore `▸` nel margine, mentre la cella attiva riceve un ulteriore contrasto; il badge in alto mostra sempre `Row X/Y`.
- **Navigazione tastiera e mouse**: `h`/`j`/`k`/`l` o frecce; `0`/`$` (prima/ultima colonna), `g`/`Home` e `G`/`End` (prima/ultima riga), `n`/`p` o `PgDn`/`PgUp` (pagine). Supporto completo al **click sinistro del mouse** (e rotellina) per selezionare qualsiasi scheda, tabella nello Schema, record/cella nella griglia, intestazione di colonna per ordinare, pillole nei bordi (`v info`, `e edit`, `a add`, `d del`, `c commit`, `^↵ run`, ecc.), tab SQL, sub-tab Inspector e badge tema.
- **Record Viewer navigabile (`v` o `Spazio`)**: apre una vista verticale a 2 colonne divise da barra verticale (`Field │ Value`) con **cursore navigabile** sui singoli campi (`↑↓`/`j`/`k` o click del mouse), scorrimento orizzontale sui valori lunghi (`←→`), copia del valore del campo (`y`) ed editing diretto del campo selezionato (`e`/`Enter` o doppio click).
- **Ordinamento e Filtro `WHERE`**: **`s`** cicla `ASC (▲)` -> `DESC (▼)` -> `OFF`; **`/`** imposta un filtro `WHERE`; **`\`** lo rimuove.
- **Modifiche in Staging**: **`e`**/`Enter` modifica la cella (`Ctrl+N` = `NULL`), **`a`** aggiunge riga `[+]`, **`d`** marca/smarca `[-]`, **`u`/`U`** Undo/Redo.

### Personalizzazione Grafica: 23 Temi + Salvataggio Automatico (`T`)

Premi **`T`** (maiuscola) da qualunque pannello in modalità normale (oppure clicca `T:<tema>` nella barra in alto) per aprire il **Selettore Temi con anteprima dal vivo**:

- **23 temi integrati**: `btop_dark`, `dracula`, `nord`, `gruvbox`, `monokai`, `tokyo_night`, `catppuccin`, `solarized_dark`, `one_dark`, `matrix`, `cyberpunk`, `amber_crt`, `crimson_ember`, `everforest`, `kanagawa`, `rose_pine`, `ayu_mirage`, `github_dark`, `material_ocean`, `palenight`, `synthwave_84`, `cobalt2`, `horizon_dark`.
- Muovendoti con `Su`/`Giù` (`j`/`k`), l'intera interfaccia dietro al modal cambia colori **in tempo reale**.
- Premendo **`Enter`**, la scelta viene applicata e **salvata automaticamente** in `~/.config/tabula/config.json` (o nel percorso indicato da `--config` / `$XDG_CONFIG_HOME/tabula/config.json`).
- Premendo **`Esc`**, viene ripristinato il tema precedente senza salvare.

### `[4]` Inspector Struttura e DDL

Mostra i dettagli letti tramite i `PRAGMA` di SQLite in cinque sotto-schede:

1. **Columns** (`PRAGMA table_info`): ordine PK, nome, tipo dichiarato, `NOT NULL`, valore di default, conteggio righe e presenza di `rowid` / `WITHOUT ROWID`.
2. **Indexes** (`PRAGMA index_list` + `PRAGMA index_info`): unicità, origine (`c`, `u`, `pk`) e colonne indicizzate.
3. **Foreign Keys** (`PRAGMA foreign_key_list`): tabella/colonna referenziata e azioni `ON DELETE` / `ON UPDATE`.
4. **Triggers**: elenco e definizione SQL dei trigger collegati alla tabella.
5. **DDL**: istruzione `CREATE ...` originale salvata in `sqlite_master`.

- Cambia sotto-scheda con **`h` / `l`** oppure **`[` / `]`**.
- Scorri il contenuto con **`j` / `k`** oppure **`PgUp` / `PgDn`**.
- Premi **`I`** (maiuscola) da qualunque pannello per eseguire `PRAGMA integrity_check`.

---

## 5. Editing Sicuro (Staging) e Anteprima SQL di Commit

A differenza di una shell SQL classica, in Tabula nessuna modifica fatta nella griglia tocca il file SQLite finché non la confermi esplicitamente nella finestra di anteprima.

```mermaid
stateDiagram-v2
    [*] --> Pulito: "Tabella caricata da SQLite"
    Pulito --> InStaging: "Modifica cella (e) / Nuova riga (a) / Marca delete (d)"
    InStaging --> InStaging: "Altre modifiche, Undo (u), Redo (U)"
    InStaging --> AnteprimaCommit: "Premi c (Commit Preview)"
    AnteprimaCommit --> InStaging: "Premi Esc o n (Annulla)"
    AnteprimaCommit --> Confermato: "Premi Enter o y (BEGIN IMMEDIATE ... COMMIT)"
    AnteprimaCommit --> InStaging: "Errore vincoli o lock SQLite (ROLLBACK automatico)"
    InStaging --> Pulito: "Premi R (Rollback staging, annullabile con u)"
    Confermato --> Pulito: "Griglia e Schema ricaricati"
```

### Indicatori visivi nella griglia

| Indicatore | Significato | Effetto al Commit |
|---|---|---|
| *(vuoto)* | Riga persistita non modificata | Nessuna istruzione SQL |
| `[~]` | Riga persistita con una o più celle modificate | Genera `UPDATE ... SET ... WHERE ...` parametrizzata |
| `[+]` | Nuova riga creata in memoria | Genera `INSERT INTO ... VALUES (...)` parametrizzata |
| `[-]` | Riga marcata per eliminazione | Genera `DELETE FROM ... WHERE ...` (prevale su eventuali `[~]` della stessa riga) |

### Finestra di Commit Preview (`c`)

Prima di scrivere su SQLite, il modal mostra:
- Riepilogo delle righe impattate (`INSERT`, `UPDATE`, `DELETE`).
- **Avvisi di sicurezza**, come tabelle prive di `PRIMARY KEY` esplicita (gestite tramite `_rowid_`) o eliminazioni massive (`>= 10` righe).
- Lo script transazionale completo racchiuso in `BEGIN IMMEDIATE; ... COMMIT;`.
- Premi **`p`** (o **`Tab`**) per alternare tra vista **Inline SQL** (valori leggibili) e **Parameterized SQL** (placeholder `?` e lista dei parametri effettivamente passati a `sqlite3`).
- Premi **`Enter`** / **`y`** per eseguire il commit atomico, oppure **`Esc`** / **`n`** per tornare alla griglia mantenendo lo staging.

> **Suggerimento:** se riporti una cella modificata al suo valore originale, Tabula rimuove automaticamente il marker `[~]` così da non generare `UPDATE` inutili.

---

## 6. Esportazione dei Dati

Premi **`x`** quando la griglia contiene dati per aprire **Export Data Grid**:

1. Premi **`Tab`** (o `Su`/`Giù`) per scegliere il formato:
   - **CSV** (standard RFC-4180)
   - **TSV** (valori separati da tabulazione)
   - **JSON** (array di oggetti formattato; eventuali BLOB codificati in esadecimale)
   - **SQL** (`BEGIN TRANSACTION; INSERT INTO ...; COMMIT;`)
2. Inserisci o modifica il percorso del file di destinazione (l'estensione si aggiorna automaticamente cambiando formato).
3. Premi **`Enter`** per salvare.

L'esportazione include gli aggiornamenti e gli inserimenti presenti in staging ed esclude le righe marcate `[-]`.

---

## 7. Database di Esempio (`examples/sample_store.sqlite`)

Nel repository è incluso un database SQLite completo e realistico di un piccolo negozio/e-commerce con dati fittizi già popolati, pensato per sperimentare subito ogni funzionalità di Tabula (paginazione, filtri, staging, trigger, viste, foreign key e avvisi `_rowid_`):

```bash
# Avvia Tabula sul database di esempio
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite

# Oppure aprilo in sola lettura per esplorarlo senza modificarlo
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite --read-only

# Rigenera da zero il database pulito dopo i tuoi esperimenti
python3 examples/create_sample_db.py
```

### Schema Relazionale (Diagramma ER)

```mermaid
erDiagram
    categories ||--o{ products : "classifica"
    customers ||--o{ sales : "effettua"
    payment_types ||--o{ sales : "regola pagamento"
    sales ||--o{ sale_items : "contiene (ON DELETE CASCADE)"
    products ||--o{ sale_items : "venduto in"

    categories {
        INTEGER id PK
        TEXT code UK
        TEXT name UK
        TEXT description
    }
    payment_types {
        INTEGER id PK
        TEXT code UK
        TEXT name UK
        TEXT provider
        REAL fee_pct
        INTEGER is_instant
        INTEGER active
    }
    customers {
        INTEGER id PK
        TEXT full_name
        TEXT email UK
        TEXT city
        TEXT country
        TEXT tier
        INTEGER active
        TEXT created_at
    }
    products {
        INTEGER id PK
        INTEGER category_id FK
        TEXT sku UK
        TEXT name
        REAL unit_price
        INTEGER stock_qty
        INTEGER active
    }
    sales {
        INTEGER id PK
        INTEGER customer_id FK
        INTEGER payment_type_id FK
        TEXT sale_date
        TEXT status
        REAL total_amount
        TEXT notes
    }
    sale_items {
        INTEGER id PK
        INTEGER sale_id FK
        INTEGER product_id FK
        INTEGER quantity
        REAL unit_price
        REAL discount_pct
    }
    app_settings {
        TEXT setting_key PK
        TEXT setting_value
        TEXT updated_at
    }
    audit_log {
        TEXT event_time
        TEXT entity
        TEXT action
        TEXT details
    }
```

### Contenuto del Database di Esempio

| Oggetto | Tipo | Righe | Scopo dimostrativo in Tabula |
|---|---|---|---|
| `categories` | Tabella | 24 | Categorie prodotto proporzionate al catalogo (`code` univoco + descrizione) |
| `payment_types` | Tabella | 10 | Metodi di pagamento normalizzati (provider, commissione `fee_pct`, `is_instant`) |
| `customers` | Tabella | 1000 | Clienti internazionali con `tier` (`standard`/`silver`/`gold`/`enterprise`) e vincolo `CHECK` |
| `products` | Tabella | 1000 | Catalogo completo di 1.000 articoli/varianti con `sku` univoco e trigger `trg_products_price_audit` |
| `sales` | Tabella | 400 | Vendite collegate via FK a `customers` e `payment_types`, con trigger `trg_sales_status_audit` |
| `sale_items` | Tabella | ~1029 | Righe di dettaglio vendita (21 pagine: ideale per testare paginazione, filtri e ordinamento) |
| `app_settings` | Tabella `WITHOUT ROWID` | 6 | Mostra il riconoscimento `WITHOUT ROWID` nell'Inspector `[4]` |
| `audit_log` | Tabella senza PK | 4 | Mostra l'editing sicuro tramite `_rowid_` e il relativo avviso in Commit Preview |
| `v_sales_summary` | Vista | 400 | Riepilogo vendite con cliente, tipo pagamento, commissione e totale (sola lettura) |
| `v_product_revenue` | Vista | 1000 | Fatturato netto e unità vendute per ciascuno dei 1.000 prodotti |
| `v_payment_type_stats` | Vista | 10 | Volume lordo, ordini e commissioni stimate per metodo di pagamento |

### Esercizi consigliati in Tabula

1. **Testare i trigger con lo staging**: apri `products`, modifica `unit_price` di un prodotto (`e`), premi `c` per vedere l'anteprima `UPDATE`, conferma (`y`), poi apri `audit_log` per osservare la nuova riga registrata automaticamente da `trg_products_price_audit`.
2. **Testare filtri e ordinamento**: apri `customers`, premi `/` e inserisci `country = 'Italy' AND tier = 'gold'`, poi ordina per `city` con `s`.
3. **Eseguire una query analitica in `[2] SQL`**:
   ```sql
   SELECT c.country, COUNT(s.id) AS num_sales, ROUND(SUM(s.total_amount), 2) AS revenue
   FROM sales s
   JOIN customers c ON c.id = s.customer_id
   WHERE s.status != 'cancelled'
   GROUP BY c.country
   ORDER BY revenue DESC;
   ```
4. **Provare il warning `_rowid_`**: modifica una cella in `audit_log` e premi `c` per verificare l'avviso automatico generato dal Commit Preview.

---

## 8. Tabella Completa dei Keybindings

### Comandi Globali (Modalità Normale)
- `1`, `2`, `3`, `4` — Focus su Schema / SQL / Grid / Inspector
- `Tab` / `Shift-Tab` — Cicla i pannelli
- `z` — Attiva/disattiva Zoom sul pannello attivo
- `T` — Apre il selettore Temi (23 temi, anteprima live, salvataggio in `config.json`)
- `r` — Aggiorna schema e tabella attiva
- `I` — Esegue `PRAGMA integrity_check`
- `c` — Apre l'anteprima SQL di Commit
- `R` — Scarta tutte le modifiche in staging (con conferma)
- `u` / `U` — Undo / Redo delle modifiche in staging
- `x` — Esporta la Data Grid
- `?` — Apre la guida rapida integrata
- `q` — Esci (chiede conferma se ci sono modifiche non committate)

### Comandi per Pannello
- **Schema `[1]`**: `j`/`k` sposta · `Enter` apri oggetto · `Spazio`/`h`/`l` chiudi/espandi · `i` oggetti interni `sqlite_*`
- **SQL `[2]`**: `e`/`i` entra in modifica · `Esc` normale · `Ctrl+Enter`/`F5` esegui · `Ctrl+L` campi tabella · `Ctrl+C`/`X`/`V` appunti · `Ctrl+Z`/`Y` undo/redo · `Ctrl+D` duplica riga · `Ctrl+K` elimina riga · `Alt+Su`/`Giù` sposta riga · `Ctrl+/` commento · `Ctrl+F`/`F3`/`Ctrl+H`/`Ctrl+G` cerca/sostituisci/vai a riga · `Ctrl+S`/`O` salva/apri `.sql` · `t`/`w` (`Ctrl+N`/`W`) tab · `[`/`]` cambia tab · `p`/`n` cronologia
- **Grid `[3]`**: `h`/`j`/`k`/`l` naviga (record evidenziato con `▸`) · `0`/`$` prima/ultima colonna · `v`/`Spazio` Record Viewer · `e`/`Enter` modifica cella (`Ctrl+N` = `NULL`) · `a` nuova riga · `d` elimina/ripristina · `s` ordina · `/` filtro `WHERE` · `\` azzera filtro · `n`/`p` pagina succ./prec.
- **Inspector `[4]`**: `h`/`l` o `[`/`]` cambia sotto-scheda · `j`/`k` scorri

---

## 9. Risoluzione dei Problemi

- **Messaggio "Terminal too small"**: Tabula richiede almeno `60` colonne per `18` righe. Allarga la finestra del terminale (il ridimensionamento `KEY_RESIZE` è gestito dinamicamente) oppure premi `q` per uscire.
- **Bordi distorti su SSH**: avvia con `--ascii` (ed eventualmente `--monochrome`).
- **"Database is locked/busy"**: un altro processo sta scrivendo sul file SQLite. Attendi o riavvia con un timeout maggiore (es. `--timeout 15`).
- **"Current grid is read-only"**: le viste, i risultati di query `SELECT` libere e i database aperti con `--read-only` non sono modificabili dalla griglia di staging. Seleziona una tabella scrivibile in `[1] Schema`.
