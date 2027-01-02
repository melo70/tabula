<p align="center">
  <img src="assets/tabula-logo.svg" alt="Tabula Logo" width="110" />
</p>

# Tabula Documentation / Documentazione Tabula

Complete bilingual documentation for **Tabula** — a zero-dependency Python `curses` SQLite terminal browser and safe staging editor.

Documentazione completa bilingue per **Tabula** — browser SQLite da terminale in puro `curses` (zero dipendenze) con editing sicuro in staging.

---

## Navigation / Indice

| Audience / Destinatario | English | Italiano |
|---|---|---|
| **User Guide** (CLI, panels, staging workflow, export, keybindings) | [English User Guide](en/user-guide.md) | [Guida Utente (Italiano)](it/guida-utente.md) |
| **Developer & Architecture Guide** (OOP design patterns, Mermaid diagrams, curses internals, SQLite safety, headless testing) | [English Developer Guide](en/developer-guide.md) | [Guida allo Sviluppo e Architettura (Italiano)](it/guida-sviluppatore.md) |
| **Unix/Linux Man Page** (`man 1 tabula`) | [`man/man1/tabula.1`](../man/man1/tabula.1) | [`man/it/man1/tabula.1`](../man/it/man1/tabula.1) |
| **Security & Audit** (Threat model, SQLite hardening, audit report) | [`docs/security/README.md`](security/README.md) | [`docs/security/security-audit.md`](security/security-audit.md) |

---

## Sample Database / Database di Esempio

A ready-to-use retail SQLite database (`customers`, `categories`, `products`, `sales`, `sale_items`, views, triggers, indexes) is included in [`examples/sample_store.sqlite`](../examples/sample_store.sqlite) with its generator script [`examples/create_sample_db.py`](../examples/create_sample_db.py):

```bash
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite
```

---

## Quick Map / Mappa Rapida

```mermaid
flowchart LR
    Hub["docs/README.md"]
    Hub --> EN_U["docs/en/user-guide.md\nUser Guide (EN)"]
    Hub --> EN_D["docs/en/developer-guide.md\nDeveloper Guide (EN)"]
    Hub --> IT_U["docs/it/guida-utente.md\nGuida Utente (IT)"]
    Hub --> IT_D["docs/it/guida-sviluppatore.md\nGuida Sviluppatore (IT)"]
    Hub --> MAN_EN["man/man1/tabula.1\nMan Page (EN)"]
    Hub --> MAN_IT["man/it/man1/tabula.1\nPagina Man (IT)"]
    Hub --> SEC["docs/security/\nSecurity & Audit"]
```
