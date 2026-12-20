# Docker-образ Календаря звонков

## Автономный запуск

Выполните команды из корня репозитория. `linux/amd64` подходит для последующего развёртывания и требует поддержки этой архитектуры в Docker.

```sh
docker build --platform linux/amd64 --tag call-calendar:local .
docker run --rm --detach --name call-calendar-local --platform linux/amd64 \
  --env PORT=18080 --publish 127.0.0.1:18080:18080 call-calendar:local
curl --fail --retry 20 --retry-all-errors --retry-delay 1 http://127.0.0.1:18080/api/health
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' call-calendar:local
docker stop call-calendar-local
```

Контейнер запускает встроенный PostgreSQL, применяет миграции и поднимает HTTP-сервер. Ожидаемый ответ `GET /api/health` — HTTP 200 с телом `{"status": "ok"}`. Страница записи открывается на [127.0.0.1:18080](http://127.0.0.1:18080/). Данные встроенной базы хранятся в файловой системе контейнера и удаляются вместе с ним.

Скрипт выполняет ту же проверку на свободном порту хоста, дополнительно проверяет страницу с обычным заголовком `Host` и с `Host: calendar.test:<PORT>`, JavaScript и каталог типов звонков и выводит идентификатор образа.

```sh
PORT=18080 sh scripts/smoke-docker.sh call-calendar:local
```

## Внешний PostgreSQL

Запустите тот же образ с переменными окружения.

| Переменная | Значение |
| --- | --- |
| `PORT` | HTTP-порт, который предоставляет хостинг. |
| `DATABASE_URL` | Строка подключения `postgresql://…`. Для Neon используйте выданный сервисом URL с параметрами SSL. |
| `DJANGO_SECRET_KEY` | Постоянный секрет Django, хранящийся в настройках хостинга. |
| `DJANGO_ALLOWED_HOSTS` | Домены приложения через запятую без схемы и пути. |
| `DJANGO_HTTPS` | `1`, когда доверенный прокси завершает TLS и устанавливает `X-Forwarded-Proto`. |

Для настроек по отдельным полям вместо `DATABASE_URL` задайте `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` и `POSTGRES_PASSWORD`. При подключении внешней БД запуск применяет миграции в ней. Пользователю базы нужны права на миграции. Бронирования и учётные записи сохраняются во внешней БД при замене контейнера приложения.

При публикации используйте неизменяемый digest образа из реестра. Сверьте `docker image inspect --format '{{.Id}}'` для скачанного артефакта с идентификатором проверенного образа на той же платформе.
