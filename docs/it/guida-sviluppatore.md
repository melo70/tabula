# Tabula — Guida allo Sviluppo e all'Architettura (Italiano)

Questa guida è progettata come un **percorso didattico approfondito sull'ingegneria del software e sulla programmazione orientata agli oggetti (OOP) in Python**, utilizzando **Tabula** come caso di studio reale. Ogni modulo, design pattern, scelta di sicurezza e meccanismo di rendering `curses` viene spiegato nei minimi dettagli con diagrammi Mermaid e riferimenti diretti al codice sorgente.

---

## Indice

1. [Filosofia Architetturale e Separazione dei Layer](#1-filosofia-architetturale-e-separazione-dei-layer)
2. [Mappa dei Moduli e Regole di Dipendenza](#2-mappa-dei-moduli-e-regole-di-dipendenza)
3. [Approfondimento sui Design Pattern](#3-approfondimento-sui-design-pattern)
   - [3.1 Repository e Facade (`db/`)](#31-repository-e-facade-db)
   - [3.2 State Store e Observer (`core/state.py`, `patterns/observer.py`)](#32-state-store-e-observer-corestatepy-patternsobserverpy)
   - [3.3 Motore di Staging Transazionale (`core/transactions.py`)](#33-motore-di-staging-transazionale-coretransactionspy)
   - [3.4 Command Pattern e Undo/Redo (`patterns/command.py`)](#34-command-pattern-e-undoredo-patternscommandpy)
   - [3.5 Strategy Pattern (`patterns/strategy.py`)](#35-strategy-pattern-patternsstrategypy)
   - [3.6 Factory Method (`patterns/factory.py`)](#36-factory-method-patternsfactorypy)
   - [3.7 Template Method e Composite (`ui/widgets/base.py`)](#37-template-method-e-composite-uiwidgetsbasepy)
4. [Rendering `curses` Sicuro e Layout Deterministico](#4-rendering-curses-sicuro-e-layout-deterministico)
5. [Flusso Completo a Runtime (dal Tasto al Commit)](#5-flusso-completo-a-runtime-dal-tasto-al-commit)
6. [Sicurezza, Insidie di SQLite e Programmazione Difensiva](#6-sicurezza-insidie-di-sqlite-e-programmazione-difensiva)
7. [Architettura di Testing Headless (senza TTY)](#7-architettura-di-testing-headless-senza-tty)
8. [Ricettario: Come Estendere Tabula](#8-ricettario-come-estendere-tabula)

---

## 1. Filosofia Architetturale e Separazione dei Layer

L'errore più frequente quando si scrive un'applicazione da terminale (TUI) è l'**accoppiamento stretto**: mescolare query `sqlite3`, stato mutabile, decodifica dei tasti e chiamate `curses.addstr()` in un unico grande ciclo `while`. Questo rende il codice fragile ai ridimensionamenti del terminale, impossibile da testare automaticamente senza un TTY reale e pericoloso quando si modificano i dati dell'utente.

Tabula risolve il problema alla radice applicando quattro principi fondamentali di ingegneria del software:

1. **Architettura a Layer Aciclici**: i livelli inferiori (`db/`, `core/`) non importano mai `curses` né alcun modulo di `ui/`. Solo `ui/` e `app.py` sanno dell'esistenza di un terminale.
2. **Unica Fonte di Verità (Single Source of Truth)**: pannello attivo, zoom, tab SQL, paginazione della griglia e modifiche in staging vivono tutti in `StateStore` (`src/tabula/core/state.py`). I widget leggono da `StateStore` e non duplicano mai i dati.
3. **Mutazioni Esplicite tramite Comandi**: ogni modifica allo staging passa da un oggetto `Command` (`src/tabula/patterns/command.py`), offrendo `Undo`/`Redo` deterministici e tracciabilità.
4. **Astrazione tramite Protocol (`typing.Protocol`) per la Testabilità**: `SafeRenderer` non dipende direttamente dalla classe C `curses.window`, bensì dal contratto `WindowProtocol`. In esecuzione riceve `stdscr`; nei test riceve `MemoryWindow`, una griglia 2D in puro Python.

```mermaid
flowchart TD
    CLI["__main__.py\nParsing argomenti CLI & Seed Demo"]
    App["app.py\nTabulaApp Controller & Event Loop"]

    subgraph UI["Layer UI (src/tabula/ui/)"]
        Layout["layout.py\nCalcolo Geometria Puro"]
        Renderer["renderer.py + theme.py\nSafeRenderer & Fallback Colori"]
        KeyMap["keymap.py\nDispatch Contestuale Tasti"]
        Widgets["widgets/\nSchemaTree, SqlEditor, DataGrid, Inspector, StatusBar, Modal"]
    end

    subgraph Patterns["Layer Patterns (src/tabula/patterns/)"]
        Factory["factory.py\nPanelFactory & ModalFactory"]
        Command["command.py\nCommandHistory & Comandi Reversibili"]
        Strategy["strategy.py\nStrategie Export & Preview DML"]
        Observer["observer.py\nInterfacce Subject & Observer"]
    end

    subgraph Core["Layer Dominio Core (src/tabula/core/)"]
        State["state.py\nStateStore (Fonte Unica di Verita)"]
        Events["events.py\nEventi Immutabili Tipizzati"]
        Tx["transactions.py\nStagingBuffer, RowKey, CommitPreview"]
    end

    subgraph DB["Layer Dati SQLite (src/tabula/db/)"]
        Repo["repository.py\nSQLiteRepository Facade"]
        Intro["introspection.py\nSchemaIntrospector (PRAGMA)"]
        Conn["connection.py\nSQLiteConnection & Quoting"]
    end

    CLI --> App
    App --> UI
    App --> Patterns
    App --> Core
    App --> DB
    Widgets --> Renderer
    Widgets --> State
    Factory --> Widgets
    Command --> State
    Command --> Repo
    Strategy --> Tx
    Strategy --> Conn
    State --> Observer
    State --> Events
    State --> Tx
    Repo --> Intro
    Repo --> Conn
    Repo --> Tx
    Intro --> Conn
    Tx --> Conn
```

> **Lezione chiave di architettura:** osserva la direzione delle frecce: vanno tutte **dall'alto verso il basso** senza cicli. `db/` ignora totalmente `ui/`, e `core/transactions.py` ignora `curses`. In teoria potresti sostituire il frontend `curses` con un'interfaccia Web o desktop senza cambiare una sola riga in `core/` o `db/`.

---

## 2. Mappa dei Moduli e Regole di Dipendenza

| Package | Responsabilità principale | Importa `curses`? | Importa `sqlite3`? |
|---|---|---|---|
| `tabula.config` | Dataclass immutabili `AppConfig` e `LayoutLimits` | No | No |
| `tabula.db` | Connessioni, quoting SQL, PRAGMA, paginazione, batch atomici | No | Sì (solo `connection.py`!) |
| `tabula.core` | Eventi tipizzati, `StateStore`, `StagingBuffer` e compilatore SQL | No | No |
| `tabula.patterns` | Design pattern GoF (`Observer`, `Command`, `Strategy`, `Factory`) | No (solo `factory.py` istanzia i widget) | No |
| `tabula.ui` | Calcolo layout, safe renderer, temi, keymap, widget e modal | Sì | No |
| `tabula.app` | Controller che coordina input -> comandi -> stato -> rendering | Sì | No |

Un dettaglio didattico prezioso: **solo `src/tabula/db/connection.py` importa direttamente `sqlite3`**. Confinare il driver di database in un singolo modulo è un'applicazione rigorosa dei pattern **Adapter** e **Facade**: tutte le eccezioni specifiche di `sqlite3` (`sqlite3.OperationalError`, ecc.) vengono tradotte in un punto unico nelle eccezioni di dominio (`DatabaseLockedError`, `ReadOnlyDatabaseError`, `SQLiteError`).

---

## 3. Approfondimento sui Design Pattern

### 3.1 Repository e Facade (`db/`)

**Problema:** usare `sqlite3` direttamente sparge ovunque la gestione della connessione, le transazioni implicite di Python, il parsing dei `PRAGMA`, l'escaping degli identificatori e la paginazione.

**Soluzione:** tre classi coese in cui `SQLiteRepository` funge da **Facade + Repository** verso il resto del programma.

```mermaid
classDiagram
    class SQLiteConnection {
        -str _db_path
        -bool _read_only
        -Connection _conn
        +execute(sql, params) Cursor
        +fetchall(sql, params) list~Row~
        +fetchone(sql, params) Row
        +begin_immediate()
        +commit()
        +rollback()
        +pragma_table_info(table) list~Row~
        +pragma_foreign_key_list(table) list~Row~
        +pragma_index_list(table) list~Row~
        +pragma_integrity_check() list~str~
        +get_metrics() DbMetrics
    }

    class SchemaIntrospector {
        -SQLiteConnection _conn
        +load_schema_tree(include_internal) SchemaTree
        +get_table_details(name) TableDetails
        +table_has_rowid(table_name) bool
        +count_rows(name) int
        +run_integrity_check() list~str~
    }

    class SQLiteRepository {
        -SQLiteConnection _conn
        -SchemaIntrospector _introspector
        +fetch_table_page(table, limit, offset, order_by, order_desc, where_clause) QueryResult
        +execute_sql(sql, params) QueryResult
        +execute_transaction_batch(statements) BatchExecutionResult
        +load_schema_tree(include_internal) SchemaTree
        +get_table_details(name) TableDetails
    }

    SQLiteRepository --> SQLiteConnection : "delega query e transazioni"
    SQLiteRepository --> SchemaIntrospector : "delega metadati"
    SchemaIntrospector --> SQLiteConnection : "esegue PRAGMA"
```

#### Dettagli di programmazione da studiare nel codice

1. **Perché `isolation_level = None` in `SQLiteConnection._open_connection()`?**
   Di default, il modulo `sqlite3` di Python apre transazioni implicite nascoste prima di `INSERT`/`UPDATE`/`DELETE`, ma *non* prima dei DDL (`CREATE`/`ALTER`), entrando in conflitto se il programma esegue un `BEGIN IMMEDIATE` esplicito. Impostare `isolation_level = None` disattiva la magia implicita (modalità autocommit) lasciando a Tabula il controllo totale e trasparente dei confini transazionali (`BEGIN IMMEDIATE` -> istruzioni -> `COMMIT` o `ROLLBACK`).
2. **Doppia barriera per la modalità Read-Only**:
   Quando l'utente passa `--read-only`, `SQLiteConnection` combina due protezioni:
   - Apertura via URI SQLite `file:<path-codificato>?mode=ro` (blocco a livello di filesystem/VFS).
   - Esecuzione di `PRAGMA query_only = ON` (blocco a livello di motore SQLite, efficace anche su `:memory:`).
3. **Identità univoca delle righe (`RowKey`) e rilevamento `WITHOUT ROWID`**:
   In `SchemaIntrospector.table_has_rowid()`, invece di affidarsi solo a una regex sul DDL (fragile), Tabula interroga il motore direttamente con `SELECT _rowid_ FROM "tbl" LIMIT 0`.
   Poi `SQLiteRepository.fetch_table_page()` costruisce `RowKey` in modo intelligente:
   - Se la tabella ha una `PRIMARY KEY` (singola o composita), `RowKey` memorizza le coppie `(colonna_pk, valore)`.
   - Se non ha una PK esplicita ma possiede `_rowid_`, `fetch_table_page()` antepone `_rowid_ AS "__tabula_rowid__"` alla `SELECT`, lo salva in `RowKey(..., uses_rowid=True)` e lo rimuove dalle colonne visibili: l'utente vede una griglia pulita, ma ogni modifica colpisce esattamente la riga giusta!
   - Le viste ricevono `is_editable = False` e `row_key = None`.

---

### 3.2 State Store e Observer (`core/state.py`, `patterns/observer.py`)

**Problema:** se l'utente esegue un `CREATE TABLE` nell'editor `[2] SQL`, l'albero `[1] Schema` deve ricostruire subito la lista visibile senza che `ExecuteSqlCommand` conosca o importi `SchemaTreeWidget`.

**Soluzione:** `StateStore` eredita da `Subject` (`patterns/observer.py`). Ogni pannello eredita da `Observer` (`ui/widgets/base.py`) e si registra automaticamente nel costruttore `Panel.__init__()`.

```mermaid
classDiagram
    class Subject {
        -_observers: dict
        -_callbacks: dict
        +attach(observer, kind)
        +detach(observer, kind)
        +subscribe(callback, kind)
        +notify(event)
    }

    class Observer {
        <<abstract>>
        +on_event(event)*
    }

    class StateStore {
        +active_panel: PanelId
        +zoomed_panel: PanelId
        +schema_tree: SchemaTree
        +grid: GridState
        +staging: StagingBuffer
        +sql_tabs: list~SqlTabState~
        +set_active_panel(panel)
        +set_schema_tree(tree, reason)
        +apply_query_result(result)
        +notify_staging_changed(action)
    }

    class Panel {
        <<abstract>>
        +on_event(event)
    }

    class SchemaTreeWidget {
        +on_event(event)
        +rebuild()
    }

    Subject <|-- StateStore
    Observer <|.. Panel
    Panel <|-- SchemaTreeWidget
    Subject --> Observer : "notifica eventi"
```

#### Pillola di Python avanzato: ereditarietà di Dataclass `frozen` (`core/events.py`)

In `src/tabula/core/events.py`, tutti gli eventi derivano da `Event` (con attributo discriminante `kind: EventKind`). Nelle `@dataclass` di Python, se la classe padre definisce un campo con valore di default e la sottoclasse aggiunge campi obbligatori senza default, Python solleva `TypeError: non-default argument follows default argument`.

Tabula risolve il problema in modo elegante con `field(default=..., init=False)`:

```python
@dataclass(frozen=True)
class Event:
    kind: EventKind = field(init=False)

@dataclass(frozen=True)
class SchemaChangedEvent(Event):
    reason: str = ""
    kind: EventKind = field(default=EventKind.SCHEMA_CHANGED, init=False)
```

Poiché `init=False` esclude `kind` dai parametri di `__init__`, le sottoclassi possono dichiarare liberamente campi posizionali obbligatori, garantendo al contempo che ogni evento porti il proprio `EventKind` immutabile.

---

### 3.3 Motore di Staging Transazionale (`core/transactions.py`)

`StagingBuffer` è il cuore del modello sicuro stile DBeaver. Mantiene in memoria tre dizionari distinti:

1. `_updates: dict[RowKey, dict[str, CellChange]]` — associa una riga persistita alle colonne modificate, salvando sia `old_value` (il valore originale nel DB) sia `new_value`.
2. `_inserts: dict[int, StagedInsert]` — nuove righe aggiunte in memoria, identificate da un `temp_id` progressivo.
3. `_deletes: dict[RowKey, StagedDelete]` — righe esistenti marcate per l'eliminazione.

```mermaid
flowchart TD
    Stage["StagingBuffer"] --> Deletes["1. Compila DELETE\n(per ogni RowKey in _deletes)"]
    Deletes --> Updates["2. Compila UPDATE\n(per ogni RowKey in _updates\nSALTA se RowKey e in _deletes)"]
    Updates --> Inserts["3. Compila INSERT\n(per ogni StagedInsert in _inserts\nordinati per temp_id)"]
    Inserts --> Warnings["Raccoglie Warning\n(fallback _rowid_, bulk delete >= 10)"]
    Warnings --> Preview["CommitPreview\nBEGIN IMMEDIATE; ... COMMIT;"]
```

#### Scelte sottili ma decisive dentro `StagingBuffer`

- **Perché l'ordine rigoroso `DELETE -> UPDATE -> INSERT`?**
  Immagina di marcare per eliminazione la riga con `id = 5` (o con una email `UNIQUE`) e contemporaneamente inserire una nuova riga con lo stesso `id = 5`. Eseguire prima `INSERT` causerebbe un errore `UNIQUE constraint failed`! Eseguire `DELETE`, poi `UPDATE`, poi `INSERT` dentro la stessa transazione evita collisioni evitabili sui vincoli di unicità.
- **Perché saltare `UPDATE` sulle righe presenti in `_deletes`?**
  Se l'utente modifica una cella della riga 1 e poi decide di eliminarla, emettere una `UPDATE` prima della `DELETE` è inutile e rischierebbe persino di fallire un vincolo `CHECK` su una riga destinata a sparire.
- **Pulizia automatica type-aware al ripristino del valore originale**:
  In `stage_update()` controlliamo `new_value == base_original and type(new_value) is type(base_original)`. Perché verificare anche `type(...)`? Perché in Python `1 == True` e `1 == 1.0` sono veri! Confrontare valore e tipo garantisce precisione (non confonde `1` con `1.0`), mentre riscrivere esattamente il valore originale rimuove subito il flag `[~]`.
- **Sostituzione sicura dei placeholder (`SqlStatement.render_literal_sql`)**:
  Per mostrare l'anteprima SQL leggibile non bisogna **mai** usare un banale `sql.replace("?", literal, 1)`: se un nome di tabella o una stringa SQL contiene già il carattere `?`, la sostituzione corromperebbe la query! `render_literal_sql()` implementa un piccolo scanner a stati che riconosce stringhe tra apici singoli (`'...'` con escape `''`) e identificatori tra doppi apici (`"..."` con escape `""`), sostituendo soltanto i `?` fuori dalle virgolette.

---

### 3.4 Command Pattern e Undo/Redo (`patterns/command.py`)

**Problema:** l'utente si aspetta che `u` (Undo) e `U` (Redo) funzionino in modo coerente su modifiche cella, inserimenti, marcature di eliminazione e persino su un rollback accidentale dello staging — ma **non** dopo un `COMMIT` ormai persistito su SQLite.

**Soluzione:** ogni azione mutante è incapsulata in una sottoclasse di `Command` gestita da `CommandHistory`.

```mermaid
classDiagram
    class Command {
        <<abstract>>
        +description: str
        +is_undoable: bool
        +execute()*
        +undo()*
    }

    class CommandHistory {
        -_undo_stack: list~Command~
        -_redo_stack: list~Command~
        -_max_depth: int
        +execute(command)
        +undo() Command
        +redo() Command
        +clear()
    }

    class EditCellCommand {
        -_previous_change: CellChange
        +execute()
        +undo()
    }

    class InsertRowCommand {
        -_created: StagedInsert
        +execute()
        +undo()
    }

    class ToggleDeleteRowCommand {
        -_was_deleted: bool
        +execute()
        +undo()
    }

    class RollbackStagingCommand {
        -_snapshot: tuple
        +execute()
        +undo()
    }

    class CommitStagingCommand {
        +is_undoable = False
        +execute()
    }

    class ExecuteSqlCommand {
        +is_undoable = False
        +execute()
    }

    CommandHistory o-- Command
    Command <|-- EditCellCommand
    Command <|-- InsertRowCommand
    Command <|-- ToggleDeleteRowCommand
    Command <|-- RollbackStagingCommand
    Command <|-- CommitStagingCommand
    Command <|-- ExecuteSqlCommand
```

#### Come `Undo` / `Redo` resta sempre esatto

1. `EditCellCommand` salva `_previous_change` restituito da `staging.stage_update()`. Se la cella era pulita (`None`), `undo()` la pulisce; se invece era già stata modificata (`"Bob"` -> `"Charlie"`), `undo()` ripristina `"Bob"` senza perdere la prima modifica.
2. `InsertRowCommand` conserva `self._created.temp_id`. Se fai `Undo` e poi `Redo`, la riga viene ricreata con lo **stesso `temp_id`**, mantenendo validi eventuali `EditStagedInsertCellCommand` successivi nello stack di redo!
3. `RollbackStagingCommand` combina il **Command Pattern** con un **Memento** leggero (`staging.snapshot()` / `restore_snapshot()`): anche un `R` (Rollback) premuto per errore è immediatamente recuperabile con `u`!
4. `CommitStagingCommand` imposta `is_undoable = False` e `TabulaApp` svuota `CommandHistory` dopo un commit riuscito.

---

### 3.5 Strategy Pattern (`patterns/strategy.py`)

Tabula applica lo **Strategy Pattern** in due sottosistemi per rispettare il **Principio Open/Closed** (aperto alle estensioni, chiuso alle modifiche):

```mermaid
classDiagram
    class ExportStrategy {
        <<abstract>>
        +format_name: str
        +file_extension: str
        +export(columns, rows, table_name)* str
    }

    class CsvExportStrategy
    class TsvExportStrategy
    class JsonExportStrategy
    class SqlInsertExportStrategy

    class ExportStrategyRegistry {
        -_strategies: dict~str, ExportStrategy~
        +register(strategy)
        +get(format_name) ExportStrategy
        +list_formats() list~str~
    }

    class DmlPreviewStrategy {
        <<abstract>>
        +name: str
        +render_script(statements)* str
    }

    class ParameterizedSqlDmlStrategy
    class InlineLiteralSqlDmlStrategy

    ExportStrategy <|-- CsvExportStrategy
    ExportStrategy <|-- TsvExportStrategy
    ExportStrategy <|-- JsonExportStrategy
    ExportStrategy <|-- SqlInsertExportStrategy
    ExportStrategyRegistry o-- ExportStrategy

    DmlPreviewStrategy <|-- ParameterizedSqlDmlStrategy
    DmlPreviewStrategy <|-- InlineLiteralSqlDmlStrategy
```

- `ExportModal` non contiene nessuna catena `if/elif` sui formati: interroga `ExportStrategyRegistry.list_formats()` e delega la serializzazione alla strategia scelta.
- `CommitPreviewModal` usa `DmlPreviewStrategy` per commutare istantaneamente (tasto `p`) tra script SQL con valori inline e script parametrizzato con `?`.

---

### 3.6 Factory Method (`patterns/factory.py`)

`PanelFactory` e `ModalFactory` centralizzano la costruzione degli oggetti UI:
- `PanelFactory.create_panel(PanelId)` istanzia ogni pannello associandolo correttamente a `StateStore`.
- `ModalFactory` offre costruttori semantici (`create_cell_editor`, `create_filter_input`, `create_commit_preview`, `create_error`, `create_help`) evitando duplicazione di configurazioni nel controller `TabulaApp`.

---

### 3.7 Template Method e Composite (`ui/widgets/base.py`)

Ogni pannello della dashboard estende `Panel(Widget, Observer)`:

```mermaid
classDiagram
    class Widget {
        <<abstract>>
        +render(renderer, rect, focused)*
    }

    class CompositeWidget {
        -_children: list
        +add_child(widget, rect, focused)
        +render(renderer, rect, focused)
    }

    class Panel {
        <<abstract>>
        +title: str*
        +right_badge() str
        +render(renderer, rect, focused)
        #_render_content(renderer, inner, focused)*
    }

    class SchemaTreeWidget
    class SqlEditorWidget
    class DataGridWidget
    class InspectorWidget

    Widget <|-- CompositeWidget
    Widget <|-- Panel
    CompositeWidget o-- Widget
    Panel <|-- SchemaTreeWidget
    Panel <|-- SqlEditorWidget
    Panel <|-- DataGridWidget
    Panel <|-- InspectorWidget
```

- **Template Method (`Panel.render`)**: definisce lo scheletro invariante di disegno — verifica le dimensioni minime, aggiunge `| ZOOM` al badge se necessario, disegna la cornice `btop`-like tramite `renderer.draw_titled_box()`, calcola il rettangolo interno `inner` e invoca il metodo astratto `_render_content(renderer, inner, focused)`. Ogni sottoclasse implementa solo il proprio contenuto interno.
- **Composite (`CompositeWidget`)**: `TabulaApp.render_frame()` raccoglie i pannelli visibili in un `CompositeWidget` e li disegna in modo uniforme.

---

## 4. Rendering `curses` Sicuro e Layout Deterministico

### Perché `curses` grezzo va spesso in crash nei terminali reali

Chi scrive TUI direttamente su `curses` incontra quasi sempre eccezioni `curses.error` in quattro casi classici:
1. Scrivere sull'**ultimissima cella in basso a destra** `(height - 1, width - 1)` (dopo la scrittura `curses` prova ad avanzare il cursore oltre il bordo e solleva `curses.error`).
2. Scrivere una stringa più larga dello spazio rimasto dopo un ridimensionamento.
3. Passare caratteri `\n`, `\r` o caratteri di controllo contenuti nei dati del database (che spostano il cursore su righe sbagliate).
4. Invocare `curses.start_color()` o `curses.curs_set(0)` su terminali monocromatici o minimali (`TERM=dumb`).

### Come `SafeRenderer` e `LayoutEngine` ottengono l'estetica `btop` ad incroci chiusi (`renderer.py`, `layout.py`)

1. **Angoli curvi e bordi condivisi senza spazi**: in `LayoutEngine.compute()`, il pannello sinistro (`Schema`) e i pannelli destri (`SQL`/`Inspector` e `Grid`) **condividono** esattamente la stessa colonna divisoria (`split_x`) e la stessa riga divisoria orizzontale (`split_y`), eliminando i doppi bordi `││` o spazi vuoti.
2. **Focus painting + chiusura giunzioni (`LayoutRects.render_junctions`)**: `TabulaApp.render_frame()` disegna prima i pannelli non attivi e per **ultimo** il pannello con focus (così il suo colore `BORDER_ACTIVE` prevale sui bordi condivisi), quindi ricuce esattamente i 4 punti di incrocio con `┬`, `┴`, `├`, `┤`. Allo stesso modo `DataGridWidget` usa `draw_closed_h_divider()` per chiudere la linea sotto gli header con `├────┼────┤`.
3. **13 Temi + Persistenza JSON (`theme.py`, `config.py`)**: ogni `ThemePalette` dichiara sia indici `256-color` sia fallback `8-color`, più il fallback monocromatico puro; `Theme.set_theme()` aggiorna in diretta le coppie `curses.init_pair()` (abilitando la live preview del `ThemePickerModal`), mentre `ConfigStore` salva atomicamente (`.tmp` + `replace()`) in `~/.config/tabula/config.json`.
4. **Decodifica sequenze estese (`Ctrl+Enter`, `Shift`/`Ctrl`/`Alt+Frecce`)**: `_curses_main` attiva `curses.raw()` (così `Ctrl+C`/`S`/`X`/`V`/`Z`/`L` non vengono intercettati dal driver TTY) e `curses.nonl()` (distinguendo `Enter = 13` da `Ctrl+J = 10`), mentre `_read_key()` decodifica con `nodelay(True)` le sequenze ANSI CSI-u/xterm (`[13;5u`, `[27;5;13~`, `[1;2A..D`, `[1;3A..B`, `[1;5C..D`).
5. **Sicurezza `curses`**: `sanitize_single_line()` rimuove caratteri di controllo, `put_str()` sottrae 1 colonna sull'ultima riga per evitare la trappola della cella `(height-1, width-1)` e protegge ogni `addstr()` con `try / except curses.error`.

### Geometria Pura del Layout (`src/tabula/ui/layout.py`)

`LayoutEngine.compute(height, width, zoomed_panel)` è una funzione pura priva di side-effect:

```mermaid
flowchart LR
    Input["Input: (height, width, zoomed_panel)"] --> Check{"height < 18\no width < 60?"}
    Check -- "Si" --> Small["too_small = True\nMostra avviso di ridimensionamento"]
    Check -- "No" --> Zoom{"zoomed_panel\nattivo?"}
    Zoom -- "Si" --> Full["zoom_rect = (1, 0, height-2, width)\nIl pannello attivo riempie il corpo"]
    Zoom -- "No" --> Split["Split Dashboard:\nleft_w = clamp(25% di width, 20..40)\ntop_right_h = clamp(42% di body_h, 7..body_h-7)\nbottom_right_h = body_h - top_right_h"]
```

Poiché `LayoutEngine` opera solo su interi e restituisce `Rect` immutabili, proprietà come *assenza di sovrapposizioni*, *copertura completa* e *dimensioni non negative* sono verificate automaticamente in `tests/test_layout.py`.

---

## 5. Flusso Completo a Runtime (dal Tasto al Commit)

Il diagramma di sequenza seguente mostra l'intero percorso di una modifica cella in `[3] Grid` fino al `COMMIT` atomico su SQLite:

```mermaid
sequenceDiagram
    actor Utente
    participant App as TabulaApp
    participant KeyMap as KeyMap
    participant Modal as InputModal / CommitPreviewModal
    participant Hist as CommandHistory
    participant State as StateStore / StagingBuffer
    participant Repo as SQLiteRepository

    Utente->>App: Premi 'e' su una cella della Grid
    App->>KeyMap: resolve('e', GRID)
    KeyMap-->>App: Action.EDIT_CELL
    App->>Modal: ModalFactory.create_cell_editor(...)
    Utente->>App: Digita "Alice" + Enter
    App->>Modal: handle_key(Enter)
    Modal-->>App: ModalResult(confirmed=True, value="Alice")
    App->>Hist: execute(EditCellCommand)
    Hist->>State: staging.stage_update(row_key, col, orig, "Alice")
    State-->>App: notify(TransactionChangedEvent)

    Utente->>App: Premi 'c' (Commit Preview)
    App->>State: staging.build_commit_preview()
    State-->>App: CommitPreview(statements, warnings, script)
    App->>Modal: ModalFactory.create_commit_preview(preview)
    Utente->>App: Premi 'y' (Conferma Commit)
    App->>Modal: handle_key('y')
    Modal-->>App: ModalResult(confirmed=True)
    App->>Hist: execute(CommitStagingCommand)
    Hist->>Repo: execute_transaction_batch(statements)
    Repo->>Repo: BEGIN IMMEDIATE -> execute(?) -> COMMIT
    Repo-->>Hist: BatchExecutionResult(rows_affected=1)
    Hist->>State: staging.rollback() & notify(commit)
    App->>App: history.clear() & refresh_schema()
```

---

## 6. Sicurezza, Insidie di SQLite e Programmazione Difensiva

1. **Prevenzione della SQL Injection**:
   - Gli **identificatori** (nomi di tabelle, colonne, indici) in SQLite non possono usare placeholder `?`. Tabula passa ogni identificatore attraverso `quote_ident(name)` (`src/tabula/db/connection.py`), che rifiuta byte `NUL` (`\x00`), raddoppia ogni `"` interno in `""` e racchiude tutto tra doppi apici `"..."`.
   - Tutti i **valori** in `INSERT`, `UPDATE`, `DELETE`, `LIMIT` e `OFFSET` sono sempre parametrizzati con `?`.
   - **Validazione colonna di ordinamento**: `fetch_table_page()` verifica che `order_by` appartenga realmente alle colonne lette da `PRAGMA table_info` prima di costruire la clausola `ORDER BY`.
2. **Gestione dei Lock SQLite**:
   - `PRAGMA busy_timeout` è configurato a partire da `--timeout`.
   - Usare `BEGIN IMMEDIATE` acquisisce subito il lock `RESERVED` all'inizio della transazione, evitando il classico deadlock di upgrade (`SQLITE_BUSY` immediato che ignora `busy_timeout`) tipico di `BEGIN DEFERRED`.
   - Gli errori `OperationalError` con `"locked"` o `"busy"` vengono intercettati come `DatabaseLockedError` e mostrati in un modal chiaro senza perdere le modifiche in staging.
3. **Risposta istantanea del tasto `Esc`**:
   - Di default `curses` attende ~1000ms dopo `Esc` (`27`) per capire se segue una sequenza escape ANSI. `TabulaApp.run()` imposta `os.environ.setdefault("ESCDELAY", "25")` prima di `curses.wrapper()`, rendendo la chiusura dei modal e l'uscita dalla modalità INSERT immediati.

---

## 7. Architettura di Testing Headless (senza TTY)

Uno dei requisiti più importanti del progetto è che **tutta la logica di staging, generazione SQL, introspezione, layout e rendering UI sia testabile in modo deterministico senza un terminale reale**:

- `tests/test_transactions.py`: verifica quoting identificatori, annullamento automatico se il valore torna all'originale, ordine `DELETE -> UPDATE -> INSERT`, avvisi `_rowid_`, rollback atomico su violazione di vincoli e blocco scritture in `--read-only`.
- `tests/test_introspection.py`: testa categorizzazione `sqlite_master`, oggetti interni, `PRAGMA` (colonne, FK, indici, trigger), `WITHOUT ROWID`, paginazione/ordinamento/filtro e `classify_sql`.
- `tests/test_layout.py`: verifica gli invarianti dello split dashboard, il fallback per terminali piccoli, la modalità zoom e il clipping estremo di `SafeRenderer` tramite `MemoryWindow`.
- `tests/test_command_undo_redo.py`: verifica stack Undo/Redo multi-step, notifiche Observer, undo del rollback e refresh automatico dello schema su DDL.
- `tests/test_strategies_and_ui.py`: verifica tutte e quattro le strategie di export ed esegue un intero flusso end-to-end su `TabulaApp` disegnando su `MemoryWindow`.
- `examples/create_sample_db.py` e `examples/sample_store.sqlite`: fixture retail riproducibile che esercita tutti i casi limite SQLite gestiti da Tabula — viste aggregate (`v_sales_summary`, `v_product_revenue`), vincoli FK (`ON DELETE CASCADE` / `RESTRICT`), vincoli `CHECK`, trigger `AFTER UPDATE` (`trg_products_price_audit`, `trg_sales_status_audit`), paginazione multi-pagina (`sale_items`), tabelle `WITHOUT ROWID` (`app_settings`) e tabelle prive di PK basate su `_rowid_` (`audit_log`) — verificata automaticamente in `tests/test_sample_db.py`.

Comando per eseguire tutta la suite:

```bash
PYTHONPATH=src pytest -v
```

---

## 8. Ricettario: Come Estendere Tabula

### Aggiungere un nuovo formato di Export (es. Tabella Markdown)

1. Crea una sottoclasse di `ExportStrategy` in `src/tabula/patterns/strategy.py`:
   ```python
   class MarkdownExportStrategy(ExportStrategy):
       @property
       def format_name(self) -> str:
           return "MD"

       @property
       def file_extension(self) -> str:
           return ".md"

       def export(self, columns, rows, *, table_name=None) -> str:
           header = "| " + " | ".join(columns) + " |"
           sep = "| " + " | ".join("---" for _ in columns) + " |"
           body = [
               "| " + " | ".join("" if v is None else str(v) for v in row) + " |"
               for row in rows
           ]
           return "\n".join([header, sep, *body]) + "\n"
   ```
2. Registrala in `ExportStrategyRegistry.__init__()`.
3. `ExportModal` includerà automaticamente il nuovo formato senza modificare una riga della UI!

### Aggiungere un nuovo Comando reversibile (Undo/Redo)

1. Crea una sottoclasse di `Command` in `src/tabula/patterns/command.py` implementando `description`, `execute()` e `undo()`.
2. Salva nell'istanza solo il delta minimo necessario a invertire `execute()`.
3. Eseguilo dal controller tramite `self.history.execute(MioNuovoCommand(...))`.
4. Aggiungi un test in `tests/test_command_undo_redo.py` che verifichi l'idempotenza di `execute -> undo -> redo`.
