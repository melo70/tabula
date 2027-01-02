# Tabula — Security & Data Integrity Audit Report

- **Target**: Tabula (`src/tabula/`, `scripts/install-man.sh`, `.github/workflows/publish-pypi.yml`)
- **Data Audit**: 2027-01-02
- **Stato**: **Tutti gli 11 finding risolti e coperti da test automatici (`tests/test_security_hardening.py`)**

---

## Tabella Riepilogativa

| ID | Severità | Area | Titolo | Stato |
|---|---|---|---|---|
| SEC-01 | **HIGH** | SQLite / Read-Only | Bypass `--read-only` via `PRAGMA query_only = OFF`, `ATTACH`, URI `file:` e Writable CTE | **RESOLVED** |
| SEC-02 | **HIGH** | Data Integrity | `WHERE pk IS NULL`, alias spoofing `SELECT ... AS pk`, `_rowid_` TOCTOU e assenza check `rowcount == 1` | **RESOLVED** |
| SEC-03 | **HIGH** | Data Integrity | `PRAGMA foreign_keys` disabilitato di default su nuove connessioni SQLite | **RESOLVED** |
| SEC-04 | **HIGH** | Untrusted DB / DoS | Assenza `PRAGMA trusted_schema = OFF`, `COUNT(*)` su viste all'avvio e filtro `WHERE` non parentesizzato | **RESOLVED** |
| SEC-05 | **HIGH** | Export | CSV/TSV Formula Injection (CWE-1236) verso Excel / LibreOffice Calc | **RESOLVED** |
| SEC-06 | **MEDIUM-HIGH** | Export / Preview | Edge-case `format_sql_literal()` su `NaN`, `±Inf` e troncamento silenzioso su byte `NUL` (`\x00`) | **RESOLVED** |
| SEC-07 | **MEDIUM-HIGH** | Filesystem I/O | Sovrascrittura file senza conferma, lettura file senza cap/check `is_file()`, `.json.tmp` prevedibile & permessi config | **RESOLVED** |
| SEC-08 | **MEDIUM** | Memory / DoS | `fetchall()` illimitato in `execute_sql()` e amplificazione memoria in `VimEngine._paste()` (`999p`) | **RESOLVED** |
| SEC-09 | **MEDIUM** | Terminal / UI | Combining marks Unicode (`Mn`/`Me`) nella Commit Preview e Data Grid | **RESOLVED** |
| SEC-10 | **MEDIUM** | CI/CD Supply Chain | Job unico `build`+`publish` con `id-token: write` esposto ai test e action Node 20 deprecate | **RESOLVED** |
| SEC-11 | **LOW** | Installer Script | Symlink clobbering e `--prefix ""` in `scripts/install-man.sh` con `sudo` | **RESOLVED** |

---

## Dettaglio Finding e Remediation Implementate

### SEC-01 — Bypass `--read-only` (HIGH) — RESOLVED
- **Rischio**: in sola lettura era possibile eseguire `PRAGMA query_only = OFF` seguito da `ATTACH DATABASE`, oppure Writable CTE (`WITH ... INSERT/UPDATE/DELETE`) classificate erroneamente come `READ`, o passare una URI `file:db?mode=rwc` con `--read-only`.
- **Fix applicata**:
  - `src/tabula/db/connection.py`: introdotto `_read_only_authorizer()` tramite `conn.set_authorizer()` (whitelist stretta su `SQLITE_SELECT`, `SQLITE_READ`, `SQLITE_FUNCTION`, `SQLITE_RECURSIVE` e soli PRAGMA di lettura senza argomento di assegnazione) + `_enforce_readonly_uri()` che forza sempre `mode=ro`.
  - `src/tabula/db/repository.py`: `classify_sql()` ispeziona le CTE `WITH` (dopo aver rimosso stringhe/commenti) classificando `WITH ... INSERT/UPDATE/DELETE/REPLACE` come `StatementKind.WRITE`.

### SEC-02 — Integrità Dati su Staging, PK `NULL`, Alias e `_rowid_` (HIGH) — RESOLVED
- **Rischio**: `WHERE pk IS NULL` colpiva più righe; `SELECT other AS id` generava `RowKey` falsificati; modifiche concorrenti o `VACUUM` su tabelle `_rowid_` potevano alterare la riga sbagliata senza errore.
- **Fix applicata**:
  - `src/tabula/core/transactions.py`: `RowKey.where_clause()` solleva `ValueError` su valori chiave `None`; aggiunti optimistic concurrency guards sulle colonne originali per `UPDATE`/`DELETE` via `_rowid_`.
  - `src/tabula/db/repository.py`: `fetch_table_page()` e `_resolve_query_row_keys()` rifiutano PK con `NULL`; `_detect_single_table_select()` rifiuta proiezioni con alias `AS` o espressioni; `execute_transaction_batch()` verifica `cur.rowcount == 1` su ogni `UPDATE`/`DELETE` ed esegue `ROLLBACK` immediato in caso di conflitto.

### SEC-03 — `PRAGMA foreign_keys` Disabilitato di Default (HIGH) — RESOLVED
- **Rischio**: cancellazioni/aggiornamenti in staging non applicavano vincoli `FOREIGN KEY` né `ON DELETE RESTRICT/CASCADE`.
- **Fix applicata**: `src/tabula/db/connection.py` esegue `PRAGMA foreign_keys = ON` su ogni connessione aperta.

### SEC-04 — Database SQLite Non Fidati e Filtro `WHERE` (HIGH) — RESOLVED
- **Rischio**: viste ricorsive/ostili eseguite al boot tramite `COUNT(*)`, `trusted_schema` attivo di default, e filtro `WHERE` concatenato senza parentesi né blocco `;`.
- **Fix applicata**:
  - `src/tabula/db/connection.py`: `PRAGMA trusted_schema = OFF` + context manager `query_step_limit()` (`set_progress_handler`).
  - `src/tabula/db/introspection.py`: `load_schema_tree()` conta solo le tabelle fisiche (protette da `query_step_limit`) senza eseguire viste arbitrarie all'avvio.
  - `src/tabula/db/repository.py`: filtro sempre racchiuso in `WHERE (...)` con rifiuto di `;` fuori da stringhe letterali.

### SEC-05 — CSV/TSV Formula Injection (CWE-1236) (HIGH) — RESOLVED
- **Rischio**: celle inizianti con `=`, `+`, `-`, `@`, `\t`, `\r` potevano eseguire formule in Excel/Calc dopo l'esportazione.
- **Fix applicata**: `src/tabula/patterns/strategy.py` applica `_sanitize_spreadsheet_cell()` su intestazioni e celle in `CsvExportStrategy` e `TsvExportStrategy` (mantenendo inalterati i numeri negativi puri come `-19.99`).

### SEC-06 — Edge-case `format_sql_literal()` (MEDIUM-HIGH) — RESOLVED
- **Rischio**: `NaN`/`±Inf` producevano SQL invalido e stringhe con `\x00` venivano troncate dal parser SQLite.
- **Fix applicata**: `src/tabula/db/connection.py` converte `NaN` → `NULL`, `±Inf` → `9e999`/`-9e999` e stringhe con `\x00` → `CAST(X'...' AS TEXT)`.

### SEC-07 — File I/O Sicuro e Config `0600` (MEDIUM-HIGH) — RESOLVED
- **Rischio**: sovrascrittura silenziosa di file esistenti (o del DB aperto), apertura senza limiti di file giganti/FIFO, temp file prevedibile `.json.tmp` in `ConfigStore`.
- **Fix applicata**:
  - `src/tabula/app.py`: `_write_file_safely()` blocca la sovrascrittura del DB SQLite aperto e apre `ConfirmModal(..., danger=True, default_yes=False)` su file/symlink esistenti; `_read_sql_file_bounded()` verifica `is_file()` e tetto 5 MB.
  - `src/tabula/config.py`: `ConfigStore.save()` usa `tempfile.mkstemp()` nella stessa directory con `os.chmod(fd, 0o600)` e `os.replace()` atomico.

### SEC-08 — Protezione OOM/DoS in Query e Vim Paste (MEDIUM) — RESOLVED
- **Fix applicata**: `execute_sql()` usa `fetchmany(max_rows + 1)` con flag `QueryResult.truncated`; `VimEngine._paste()` limita l'espansione a `_MAX_PASTE_CHARS = 2 * 1024 * 1024`.

### SEC-09 — Sanitizzazione Unicode Terminale (MEDIUM) — RESOLVED
- **Fix applicata**: `src/tabula/ui/renderer.py` estende `sanitize_single_line()` filtrando le categorie Unicode `Cc`, `Cf`, `Cs`, `Co`, `Mn`, `Me` tramite `unicodedata.category()`.

### SEC-10 — Isolamento Privilegi CI/CD PyPI (MEDIUM) — RESOLVED
- **Fix applicata**: `.github/workflows/publish-pypi.yml` separa `build` (`contents: read`, Node 24 actions `actions/checkout@v5`, `actions/setup-python@v6`) da `publish` (`needs: build`, `permissions: id-token: write` isolato).

### SEC-11 — Hardening `scripts/install-man.sh` (LOW) — RESOLVED
- **Fix applicata**: validazione `--prefix` non vuoto + scrittura atomica tramite `mktemp`, `chmod 0644` e `mv -f`.
