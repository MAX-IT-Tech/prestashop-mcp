---
title: fix: Harden FTS query handling for MCP search
type: fix
status: active
date: 2026-03-24
origin: docs/brainstorms/2026-03-24-prestashop-mcp-fts-query-safety-requirements.md
---

# fix: Harden FTS query handling for MCP search

## Overview

Зміна усуває падіння SQLite FTS5 `MATCH` на проблемних user queries (наприклад, `theme.yml`) у MCP-пошуку документації та хуків. План додає централізовану нормалізацію запиту, безпечний fallback і регресійні тести, не змінюючи схему БД або токенізатор.

## Problem Frame

Поточний пошук передає майже сирий рядок у `MATCH`, через що символи на кшталт крапки або некоректні операторні конструкції викликають `sqlite3.OperationalError` і ламають UX (see origin: `docs/brainstorms/2026-03-24-prestashop-mcp-fts-query-safety-requirements.md`).

## Requirements Trace

- R1. Запити типу `theme.yml`, `foo.bar`, `*.yml` не призводять до необроблених винятків; інструмент повертає результати або контрольовану відповідь.
- R2. Базова підтримка power-user FTS синтаксису (`AND/OR/NOT`, quoted phrases) зберігається, де це безпечно.
- R3. Query safety консистентно застосовується і для docs search, і для hooks search.
- SC1. `theme.yml` через MCP не падає.
- SC2. Тести покривають крапку, невалідний операторний запит, і fallback-поведінку.

## Scope Boundaries

- Не змінювати FTS schema/tokenizer (`porter unicode61`) у межах цього фіксу.
- Не намагатися вирівняти 1:1 ранжування для всіх екзотичних запитів до/після нормалізації.

## Context & Research

### Relevant Code and Patterns

- `prestashop_mcp/search_v2.py` (`search_documentation`) будує `MATCH` із сирого query та не має обробки `OperationalError`.
- `prestashop_mcp/ingest.py` (`search_hooks`) формує `" OR ".join(queries)` і теж напряму виконує `MATCH`.
- `prestashop_mcp/server.py` повертає стабільний user-facing `str` контракт (`No results found...`, `Error: ...`), який треба зберегти.
- `prestashop_mcp/ingest_v2.py` визначає FTS5 table/tokenizer; зміни тут не потрібні за scope.
- `pyproject.toml` already містить `pytest` у `dev`-залежностях, але каталог `tests/` майже порожній.

### Institutional Learnings

- Релевантні документи в `docs/solutions/` відсутні; план базується на origin doc і поточних репо-патернах.

### External References

- Не використовуємо додаткові зовнішні джерела: у репозиторії достатньо локального контексту для цього fix-рівня.

## Key Technical Decisions

- **Shared query-safety utility:** виділити спільну нормалізацію FTS user query в окремий модуль, щоб уникнути розходження між docs/hooks шляхами.
- **Two-stage execution:** спершу виконувати normal path із normalized query; при `sqlite3.OperationalError` виконувати safe fallback query.
- **Power-user compatibility by default:** логічні оператори й quoted phrases зберігати, якщо запит валідний; fallback запускати лише при фактичній SQL помилці.
- **Stable MCP response contract:** жодних stack traces назовні; tools повертають контрольовані рядкові повідомлення у поточному стилі.
- **Server-layer changes are conditional:** якщо search layer повністю гасить SQL-помилки і wrappers вже формують стабільний `str`, у `server.py` робимо лише test-coverage без обов'язкового коду.

## Open Questions

### Resolved During Planning

- Чи вводити окремий режим `simple search`? **Ні, не в цьому fix.** Достатньо fail-safe нормалізації + fallback без зміни публічного API.
- Чи поширювати зміни на hooks search? **Так.** Інакше порушується R3 та виникає непослідовний UX.
- Чи обов'язково змінювати `server.py`? **Ні.** Це decision gate: змінюємо лише за потреби, якщо tests покажуть нестабільний wrapper-контракт.

### Deferred to Implementation

- Яка саме евристика fallback дає кращий баланс recall/noise для спецсимволів (quote risky token vs tokenize to AND). Рішення приймається на рівні тестів під час реалізації.
- Чи потрібне додаткове user-visible попередження про застосований fallback. Опціонально, якщо це не ламає поточний формат відповідей.
- Як поводимось, якщо і normal-path, і fallback-path `MATCH` повертають `OperationalError` (очікувано: контрольований empty/safe результат без винятку).
- Поведінка для запиту, що після нормалізації/санітизації став порожнім (очікувано: детермінований safe outcome, без SQL-падіння).

## Implementation Units

- [ ] **Unit 1: Базовий query-safety модуль + test harness**

**Goal:** Додати спільну логіку нормалізації/ fallback-запиту та одразу підняти ізольований SQLite harness, що відтворює FTS v2-поведінку.

**Requirements:** R2, SC2 (foundation)

**Dependencies:** None

**Files:**

- Create: `prestashop_mcp/query_safety.py`
- Create: `tests/conftest.py`
- Test: `tests/test_query_safety.py`

**Approach:**

- Додати utility-функції для:
  - м’якої нормалізації risky токенів (наприклад, `word.word`, filename-like);
  - побудови fallback-запиту з безпечних токенів;
  - уніфікації політики між docs/hooks.
- Підняти test harness із FTS DDL, сумісним із v2 (`prestashop_mcp/ingest_v2.py`) для `prestashop_docs_fts` (включно з `doc_type` і `tokenize='porter unicode61'`), але з мінімальним seed dataset для fix-рівня.
- Зберегти окрему відповідальність: utility не виконує SQL, лише готує запитні рядки.
- У `conftest` зафіксувати ізоляцію БД: monkeypatch/env override для `prestashop_mcp.config.DB_PATH` до викликів search-функцій.

**Patterns to follow:**

- Мінімалістичні helper-модулі в `prestashop_mcp/` з чистими функціями.
- Існуючий стиль невеликих утилітарних шарів без додаткової інфраструктури.

**Test scenarios:**

- `theme.yml` і `foo.bar` проходять нормалізацію без порожнього результату.
- Чисті FTS вирази (`foo AND bar`, `"quoted phrase"`) не спотворюються агресивно.
- Операторні/шумові рядки (`OR`, `foo OR`) дають безпечний fallback-рядок.

**Verification:**

- Utility повертає детермінований результат для однакового input.
- Тестове оточення не залежить від локального `DB_PATH` користувача.

- [ ] **Unit 2: Захарднити docs search (`search_documentation`)**

**Goal:** Прибрати необроблені SQL винятки з docs search та зберегти якісний output.

**Requirements:** R1, R2

**Dependencies:** Unit 1

**Files:**

- Modify: `prestashop_mcp/search_v2.py`
- Test: `tests/test_search_v2.py`

**Approach:**

- Інтегрувати normal-path normalized query у `MATCH`.
- Додати `OperationalError`-шлях: повторний запит через safe fallback замість пробросу винятку.
- Гарантувати, що функція повертає список результатів або порожній список без падіння.

**Execution note:** Почати з негативних тестів (крапка/операторні edge cases), потім закривати реалізацією.

**Patterns to follow:**

- Поточний контракт повернення `List[Dict]` у `search_v2.py`.
- Локальний патерн логування помилок без аварійного завершення.

**Test scenarios:**

- `theme.yml` не викликає exception; результат визначений.
- `OR`/некоректний синтаксис не валить запит.
- Поєднання з `doc_type` і `category` фільтрами не ламається.

**Verification:**

- Відсутні необроблені `sqlite3.OperationalError` у unit-тестах docs search.
- Existing валідні запити повертають результати/порожньо у штатному форматі.

- [ ] **Unit 3: Підтягнути hooks search до тієї ж query-safety політики**

**Goal:** Забезпечити parity для `search_hooks`, щоб один проблемний термін не валив весь OR-запит.

**Requirements:** R2, R3

**Dependencies:** Unit 1

**Files:**

- Modify: `prestashop_mcp/ingest.py`
- Test: `tests/test_ingest_hooks_search.py`

**Approach:**

- Нормалізувати/санітизувати елементи `queries` перед складанням OR-виразу.
- Для помилкового `MATCH` застосувати fallback шлях, який не руйнує фільтри `hook_type` / `origin`.
- Уникати зміни зовнішнього формату повернення з `search_hooks`.
- Зафіксувати мінімальну seed-форму для hooks-тестів: узгоджені записи в `prestashop_docs`, `prestashop_docs_fts` (`rowid`), і `hooks.doc_id`.

**Patterns to follow:**

- Поточна структура SQL та join у `search_hooks`.
- Консервативні зміни без переробки схеми hooks table.

**Test scenarios:**

- Масив із risky token (`["displayHeader", "foo.bar"]`) не падає.
- Масив з операторним сміттям (`["OR", "displayHeader"]`) не валить пошук.
- Працюють комбінації з `hook_type`/`origin`.

**Verification:**

- `search_hooks` стабільно повертає `List[Dict]` для edge-case inputs.
- Нема SQL-падіння при змішаних валідних/невалідних термінах.

- [ ] **Unit 4: MCP wrapper parity + контрактні тести**

**Goal:** Гарантувати, що tools (`search_prestashop_docs`, `search_prestashop_hooks`) повертають стабільний читабельний текст у всіх safety-сценаріях.

**Requirements:** R1, R3, SC1, SC2

**Dependencies:** Unit 2, Unit 3

**Files:**

- Modify (conditional): `prestashop_mcp/server.py`
- Test: `tests/test_server_search_tools.py`

**Approach:**

- Зафіксувати поведінку wrappers при порожніх результатах і fallback-кейсах.
- Якщо нижній рівень повертає порожній/safe outcome, tools мають відрендерити наявні стандартні повідомлення без traceback.
- Якщо тести підтверджують, що wrappers already stable, обмежитись test-only змінами без diff у `server.py`.
- Тримати цей юніт як lightweight cross-layer smoke (а не дублювати всю матрицю search-layer тестів).

**Patterns to follow:**

- Існуючі форматовані відповіді в `server.py` (`Found ...`, `No results found ...`, `Error: ...`).

**Test scenarios:**

- `search_prestashop_docs("theme.yml")` повертає стабільний `str`.
- `search_prestashop_hooks(["hook.displayHeader"])` повертає стабільний `str`.
- Нема stack trace fragments у відповіді.

**Verification:**

- Контракт text-output MCP tools залишається сумісним для агентських споживачів.

## System-Wide Impact

- **Interaction graph:** `server.py` tools -> `search_v2.py` / `ingest.py` -> SQLite FTS5.
- **Error propagation:** SQL syntax faults мають гаситись у search layer і не виходити в MCP-відповідь як виняток.
- **State lifecycle risks:** зміна тільки read-path; write/indexing path не чіпається.
- **API surface parity:** публічні MCP tool names і аргументи без змін; покращується fault tolerance.
- **Integration coverage:** потрібні крос-рівневі тести wrappers + search layer, бо unit-only не доводить контракт відповіді.

## Risks & Dependencies

- Ризик over-normalization може погіршити релевантність частини power-запитів.
- Ризик непослідовності, якщо query-safety буде інтегрована лише в один із двох search-шляхів.
- Відсутність наявного тестового шару підвищує стартову вартість, але знижує майбутні регресії.

## Documentation / Operational Notes

- Оновити короткі приклади запитів у `README.md` (опційно) після реалізації; це не блокує acceptance цього fix.
- Після завершення бажано додати learning у `docs/solutions` (коли каталог буде заведено в проєкті); це follow-up, не частина delivery scope.

## Sources & References

- **Origin document:** [`docs/brainstorms/2026-03-24-prestashop-mcp-fts-query-safety-requirements.md`](docs/brainstorms/2026-03-24-prestashop-mcp-fts-query-safety-requirements.md)
- Related code: `prestashop_mcp/search_v2.py`, `prestashop_mcp/ingest.py`, `prestashop_mcp/server.py`, `prestashop_mcp/ingest_v2.py`, `pyproject.toml`
