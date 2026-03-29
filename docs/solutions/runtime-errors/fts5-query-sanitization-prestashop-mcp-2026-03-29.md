---
title: SQLite FTS5 — безпечні користувацькі запити в PrestaShop MCP
module: prestashop_mcp
date: 2026-03-29
problem_type: runtime_error
component: database
symptoms:
  - Помилка FTS5 `syntax error near "."` для запитів на кшталт `theme.yml` або `foo.bar`
  - `sqlite3.OperationalError` доходить до MCP-інструментів замість коректної відповіді
  - Той самий клас збоїв на шляхах docs і hooks пошуку (`MATCH` із «сирою» строкою)
root_cause: missing_validation
resolution_type: code_fix
severity: medium
tags:
  - sqlite
  - fts5
  - prestashop-mcp
  - query-sanitization
  - full-text-search
  - python
  - mcp
  - operational-error
---

# SQLite FTS5 — безпечні користувацькі запити в PrestaShop MCP

## Problem

Пошук документації та хуків через MCP будував вираз SQLite FTS5 `MATCH` майже з необробленого вводу користувача. Через граматику FTS5 (крапки, логічні оператори тощо) типові запити на кшталт **`theme.yml`** викликали синтаксичну помилку й інструмент падав або повертав необроблену SQL-помилку замість результатів.

## Symptoms

- Повідомлення на кшталт **`fts5: syntax error near "."`** при пошуку з крапкою в токені.
- **`sqlite3.OperationalError`** на рівні MCP tools (`search_prestashop_docs`, `search_prestashop_hooks`).
- Непередбачувана поведінка при вводі з «словом оператором» (наприклад, голий **`OR`**) або змішаних виразах.

## What Didn't Work

- Передавати рядок користувача напряму в **`MATCH ?`** лише з мінімальним екрануванням одинарних лапок — це не вирішує синтаксис FTS5 (крапка, оператори).
- Покладатися на документацію «не пишіть `.yml`» як єдиний спосіб — коректний обхід, але не продуктовий захист сервера пошуку.

## Solution

Додано шар підготовки запиту та деградації при помилці:

1. **Спільні допоміжні функції** — `prestashop_mcp/query_safety.py`
   - `normalize_fts_query()` — зокрема обгортка ризикованих токенів (як `theme.yml`) у FTS-фрази в подвійних лапках.
   - `build_fallback_fts_query()` — консервативний запит без «голих» FTS-операторів (наприклад для `OR` лише як текст — через безпечне цитування токенів).

2. **Документація (v2)** — `prestashop_mcp/search_v2.py` (`search_documentation`)
   - Спочатку виконується пошук із нормалізованим запитом.
   - При **`sqlite3.OperationalError`** — повтор із fallback-рядком.
   - Якщо обидва невалідні — повертається порожній список без винятку.

3. **Хуки** — `prestashop_mcp/ingest.py` (`search_hooks`)
   - Кожен термін з масиву `queries` проходить ту саму нормалізацію / fallback-логіку перед збиранням у **`OR`**, щоб один «поганий» токен не ламав увесь запит.

4. **Регресії** — тести під ізольовану SQLite БД з FTS5 **`porter unicode61`**, узгоджену з v2; smoke для MCP-обгорток (`tests/test_server_search_tools.py`).

**Орієнтовний потік (спрощено):**

```
primary = normalize_fts_query(user_input)
try:
    match(primary)
except OperationalError:
    match(build_fallback_fts_query(user_input))  # або порожній результат
```

## Why This Works

FTS5 **не є** «пошук як Google по рядку»: `MATCH` має власну граматику. Нормалізація знімає найчастіші синтаксичні пастки (крапка в токені, операторні слова), а fallback гарантує контрольовану деградацію замість падіння всього інструмента. Окрема обробка для hooks узгоджує поведінку двох entrypoints.

## Prevention

- Тримати **матрицю негативних кейсів** у тестах: `theme.yml`, `foo.bar`, голий `OR`, незакриті лапки, змішані запити, фільтри `doc_type` / `category`, масив `queries` для hooks.
- У CI: **`pytest`**, за бажанням **`ty check`** та **`ruff check`** після змін у пошуковому шарі.
- Після змін нормалізації — швидка **ручна перевірка через MCP** на реальному індексі (`theme.yml`, parent/child theme).

## Related Issues

- План імплементації: `docs/plans/2026-03-24-001-fix-fts-query-safety-plan.md`
- Вимоги (brainstorm): `docs/brainstorms/2026-03-24-prestashop-mcp-fts-query-safety-requirements.md`
