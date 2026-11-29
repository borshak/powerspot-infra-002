# Хостинг PowerSpot

Решения — [ADR-0008](../docs/adr/0008-static-hosting.md). Сайт — статика из `powerspot-fe-002/apps/web/dist`.
Как отдаётся каждый файл, решает контракт края во фронте (`apps/web/edge/contract.ts`); здесь — его
исполнители.

| Путь | Что |
| --- | --- |
| [`caddy/Caddyfile`](caddy/Caddyfile) | сайт на любом сервере с Caddy; адрес и каталог — из окружения |
| [`caddy/powerspot.site.caddyfile`](caddy/powerspot.site.caddyfile) | **сгенерирован** fe-002 (`npm run edge:generate`), руками не править |
| [`edge-contract.json`](edge-contract.json) | **сгенерирован** там же: контракт края данными — для исполнителей не на TS (будущий Go-сервер, ADR-0008 D7) |
| [`cloudfront/viewer-request.js`](cloudfront/viewer-request.js) | CloudFront Function: маршруты клиента → `index.html` |

## Локальная проверка (как будет на сервере)

Из `powerspot-fe-002`:

```sh
npm run e2e:edge   # сборка → Caddy с этим Caddyfile на :4280 → весь e2e + сверка заголовков
```

Нужен `caddy` в `PATH` (`brew install caddy`). Поднять руками:

```sh
cd hosting/caddy
POWERSPOT_CADDY_GLOBAL="admin off" POWERSPOT_SITE_ADDRESS=:4280 \
POWERSPOT_ROOT=../../../powerspot-fe-002/apps/web/dist caddy run --config Caddyfile --adapter caddyfile
```

`admin off` — если на машине уже работает другой Caddy (порт 2019).

## Вариант А — любой сервер с Caddy

1. DNS: запись `A`/`AAAA` домена стенда на сервер; открыты 80 и 443 (сертификат Let's Encrypt Caddy
   получит сам).
2. Скопировать `hosting/caddy/` на сервер, задать `POWERSPOT_SITE_ADDRESS=<домен>`,
   `POWERSPOT_ROOT=/srv/powerspot/site`, запустить Caddy как сервис.
3. Выкладка — в два прохода, точки входа последними (ADR-0008 D4); без `--delete`, потому что старые
   файлы с хешем ещё могут понадобиться открытой странице:

   ```sh
   rsync -a --exclude /index.html --exclude /sw.js apps/web/dist/ <host>:/srv/powerspot/site/
   rsync -a apps/web/dist/sw.js apps/web/dist/index.html <host>:/srv/powerspot/site/
   ```

   rsync пишет каждый файл во временный и переименовывает, так что файл не бывает виден наполовину.

## Вариант Б — S3 + CloudFront (как альфа Lang Driller)

Ресурсы владелец создаёт в консоли AWS один раз:

1. **Бакет S3** — приватный, без static website hosting, доступ только через CloudFront (OAC).
2. **Сертификат ACM** в `us-east-1` на домен стенда.
3. **CloudFront Function** из [`cloudfront/viewer-request.js`](cloudfront/viewer-request.js), runtime
   `cloudfront-js-2.0`, опубликовать.
4. **Политика заголовков ответа** — JSON из контракта:
   `npm run deploy -w @powerspot/web -- --headers-policy powerspot-stand-site > policy.json`, затем
   `aws cloudfront create-response-headers-policy --response-headers-policy-config file://policy.json`
   (для прода — с `--production`, без `noindex`).
5. **Дистрибуция:** origin — бакет через OAC; default root object `index.html`; viewer protocol —
   redirect to HTTPS; сжатие включено; cache policy `UseOriginCacheControlHeaders`; функция из п. 3 на
   viewer request; политика заголовков из п. 4; альтернативное имя — домен, сертификат из п. 2.
6. **DNS:** `CNAME`/`ALIAS` домена на дистрибуцию.
7. **IAM-пользователь выкладки** с правами только `s3:PutObject` на бакет и
   `cloudfront:CreateInvalidation` на дистрибуцию; профиль AWS CLI на маке владельца.

Выкладка (из `powerspot-fe-002`):

```sh
npm run build
npm run deploy -w @powerspot/web -- --dry-run      # посмотреть команды
POWERSPOT_DEPLOY_BUCKET=<бакет> POWERSPOT_DEPLOY_DISTRIBUTION_ID=<ID> POWERSPOT_DEPLOY_PROFILE=<профиль> \
  npm run deploy -w @powerspot/web
```

После выкладки — открыть сайт и проверить, что приложение предлагает обновиться (если стояла
прежняя версия).
