# Разовый аудит истории Betterleaks

13 декабря 2026 года Betterleaks 1.10.1 проверил 10 коммитов, доступных через локальные и опубликованные ссылки Git на момент аудита. Сканирование выполнено до включения проверки в CI.

| Правило | Место | Разбор |
| --- | --- | --- |
| `generic-password` | `.github/workflows/check.yml:18` в коммите `52de663` | Тестовый пароль локального контейнера PostgreSQL в GitHub Actions. Отзыв не требуется. |

Других срабатываний в этом прогоне не было. Для воспроизведения используйте `mise exec -- betterleaks git . --log-opts="--all --diff-merges=first-parent" --redact=100 --verbose`.

## Аудит перед публичной сдачей

14 декабря 2026 года Betterleaks 1.10.1 просканировал 85 коммитов, доступных на момент проверки. В отдельное зеркало вошли локальные ссылки, опубликованные ветки, теги и ссылки GitHub на PR. Сканирование проверило патчи всей доступной истории, включая файлы и строки, удалённые позднейшими коммитами. Дополнительный прогон с коммитом протокола приёмки `d973cbb` охватил 86 коммитов.

Betterleaks снова нашёл одно срабатывание `generic-password` для тестового пароля контейнера PostgreSQL в CI. Ключи, токены и действующие учётные данные сканер не обнаружил. [Срабатывание в исходном коммите](https://github.com/ShafigullinIK/ai-for-developers-project-386/blob/52de663b74279f117339889d02befdfd293d4857/.github/workflows/check.yml#L18).

```sh
(
  set -e
  audit_dir=$(mktemp -d)
  origin_url=$(git remote get-url origin)
  git clone --mirror --shared . "$audit_dir/history.git"
  git -C "$audit_dir/history.git" fetch --no-tags "$origin_url" \
    '+refs/heads/*:refs/audit/github/heads/*' \
    '+refs/tags/*:refs/audit/github/tags/*' \
    '+refs/pull/*:refs/audit/github/pull/*'
  mise exec -- betterleaks git "$audit_dir/history.git" \
    --log-opts="--all --diff-merges=first-parent" --redact=100
)
```
