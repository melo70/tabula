# Tabula Security Documentation / Documentazione Sicurezza

Questa cartella raccoglie la documentazione dedicata alla **sicurezza dei dati**, al **threat model** e agli **audit di sicurezza** di Tabula.

## Indice / Contents

- [**Security & Data Integrity Audit Report**](security-audit.md) — Report completo della code review di sicurezza (11 finding individuati e risolti su SQLite, staging, export, file I/O, terminale, Vim e CI/CD).

---

## Principi di Sicurezza di Tabula

1. **Zero Dipendenze Runtime**: nessuna libreria esterna a runtime (`curses` + `sqlite3` della standard library Python 3.11+); nessuna chiamata a `eval`, `exec`, `pickle`, `subprocess`, `os.system` o `load_extension`.
2. **Difesa in Profondità in `--read-only`**:
   - Apertura OS con `mode=ro` (anche forzando `mode=ro` sulle URI `file:`).
   - `PRAGMA query_only = ON`.
   - **`sqlite3.Connection.set_authorizer()`** con whitelist stretta che blocca scritture, DDL, `ATTACH`/`DETACH`, Writable CTE (`WITH ... INSERT/UPDATE/DELETE`) e qualsiasi `PRAGMA` di modifica (incluso `PRAGMA query_only = OFF`).
3. **Protezione contro Database SQLite Ostili / Non Fidati**:
   - `PRAGMA trusted_schema = OFF` attivo all'apertura.
   - Nessun `SELECT COUNT(*)` automatico sulle viste all'avvio + `set_progress_handler` (`query_step_limit`) contro viste/CTE ricorsive infinite (DoS).
   - `execute_sql()` limitato tramite `fetchmany(max_rows + 1)` contro OOM.
4. **Integrità Dati & Transazioni Sicure**:
   - `PRAGMA foreign_keys = ON` attivo di default.
   - Tutte le scritture DML dello staging sono parametrizzate (`?`) dentro `BEGIN IMMEDIATE; ... COMMIT;` con `ROLLBACK` automatico su errore.
   - Controllo rigoroso `cur.rowcount == 1` su ogni `UPDATE`/`DELETE` dello staging + **optimistic concurrency guards** sulle righe indirizzate via `_rowid_`.
   - Protezione anti-`PK IS NULL` (`RowKey.where_clause()` rifiuta chiavi `NULL`) e anti-alias spoofing (`SELECT other AS id` non viene mai reso editabile).
   - Filtro `WHERE` sempre parentesizzato `WHERE (...)` e protetto contro `;` multi-statement.
5. **Sicurezza Export, File I/O e Terminale**:
   - Neutralizzazione **CSV/TSV Formula Injection (CWE-1236)** di default (preservando i numeri negativi validi).
   - `format_sql_literal()` lossless su `NaN`, `±Inf` e byte `NUL` (`\x00`).
   - Conferma obbligatoria (focus su `No`) prima di sovrascrivere file/symlink in Save/Export, blocco assoluto della sovrascrittura del DB SQLite aperto, limite 5 MB + check `is_file()` in apertura `.sql`.
   - `ConfigStore.save()` atomico con `tempfile.mkstemp` + permessi `0600` (owner-only).
   - `SafeRenderer.sanitize_single_line()` filtra controlli C0/C1, `ESC`, BiDi (`Cf`) e combining marks (`Mn`/`Me`).
6. **Supply Chain CI/CD**:
   - Job GitHub Actions separati: `build` (senza `id-token: write`) e `publish` (`id-token: write` isolato, OIDC Trusted Publishing verso PyPI).
   - Installazione atomica resistente a symlink in `scripts/install-man.sh`.
