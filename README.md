# timecapsule-mailer

Lambda-функция `timecapsule-dev-mailer` приложения [TimeCapsule](https://github.com/danielmihai-cloud/timecapsule)
(Cloud Computing, ЛР7). Её запускает очередь SQS `timecapsule-dev-mail`: функция берёт события из очереди и
записывает «письма» в таблицу `notifications` базы RDS PostgreSQL. Раньше это делал веб-сервер прямо в запросе
«Seal capsule».

| Событие в очереди | Что делает функция |
| --- | --- |
| `capsule.sealed` (публикует приложение) | ждёт `MAIL_DELAY_SECONDS` и записывает «Capsule "…" was sealed for you until …» |
| запись о вызове `timecapsule-dev-opener` (поле `responsePayload`) | записывает «Your capsule "…" is now open.» для каждой открытой капсулы |

Форматы событий: [docs/events.md](https://github.com/danielmihai-cloud/timecapsule/blob/main/docs/events.md)
в репозитории приложения.

## Защита от повторов

SQS доставляет сообщение хотя бы один раз, поэтому оно может прийти дважды. В `notify()` внутри транзакции
берётся `pg_advisory_xact_lock(capsule_id)` и строка добавляется, только если такого уведомления у капсулы ещё нет
(`INSERT … SELECT … WHERE NOT EXISTS`). Две копии одного сообщения не создадут две строки, даже если выполняются
одновременно. Сообщение, которое не удалось обработать, возвращается в очередь по одному (`ReportBatchItemFailures`),
остальные сообщения пачки удаляются.

## Переменные окружения

`DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD`, `MAIL_DELAY_SECONDS` (по умолчанию 3).
Ключей доступа AWS в коде нет: Lambda-функция работает под ролью `timecapsule-dev-mailer-role`.

## Сборка

```bash
./build.sh   # создаёт function.zip: lambda_function.py + pg8000
```

Среда выполнения: Python 3.12, обработчик `lambda_function.lambda_handler`. Zip-пакет и установленные библиотеки
в репозиторий не добавляются (`.gitignore`), только `requirements.txt`.

## Проверка

```bash
pip install -r requirements.txt pytest && python -m pytest tests
```
