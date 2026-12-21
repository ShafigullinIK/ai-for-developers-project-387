# Работа с проектом

- При реализации GitHub issue до первой правки открой его отдельный worktree командой `mise run worktree:open -- NUMBER short-topic` (тема латиницей). Перейди в выведенный каталог, сообщи путь и ветку и выполняй дальнейшие команды там. На повторном запуске используй ту же копию. [Запуск, публикация PR и завершение работы](docs/agents/worktrees.md).
- В новой рабочей копии выполни `mise trust`, `mise install` и `mise run setup`. На macOS запусти PostgreSQL командой `mise daemons start postgres`, затем приложение командой `mise run dev`. [Установка и настройка портов](README.md#установка).
- Django обслуживает страницы и API. Меняй контракт в `api/main.tsp` и обновляй SDK в `frontend/generated/` командой `mise run build`. Сгенерированные файлы редактирует только генератор.
- Запусти `mise run check` и добейся успешного прогона перед завершением изменений. Для отдельной проверки типов после сборки используй `mise exec -- npm run typecheck`.
- Для отдельных проверок после сборки запускай тесты через `mise exec -- heavy -- .tools/uv/bin/uv run --locked pytest`, Ruff через `mise exec -- .tools/uv/bin/uv run --locked ruff check .` и Oxlint через `mise exec -- npm run lint`.
- Если нарушение в проверке нельзя исправить, согласуй исключение с владельцем. Укажи точное правило, место, причину и дату пересмотра.
- Для коммитов используй Conventional Commits, например `feat: add booking form`.

## Agent skills

- **Задачи и готовность** — [GitHub Issues и критерии старта](docs/agents/issue-tracker.md).
- **Метки** — [словарь ролей GitHub Issues](docs/agents/triage-labels.md).
- **Термины и решения** — [правила работы с глоссарием и ADR](docs/agents/domain.md).
- **Выбор навыка** — [каталог навыков проекта](.agents/README.md).
