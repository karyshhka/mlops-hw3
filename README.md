# NimbusDesk · ДЗ 3 по MLOps

**Есипович Карина Витальевна**

[Отчёт](reports/REPORT.md) · [Протокол](reports/PLAN.md) · [Демонстрация](DEMO.md) · [Результаты](results/) · [Трассы](results/traces.json)

Агент отвечает по документации, читает состояние вымышленного сервиса и после подтверждения создаёт обращение. Веса Qwen скачиваются один раз. Платный ключ и видеокарта не нужны.

## Быстрый запуск на Mac с Apple Silicon

Откройте распакованную папку в VS Code через File → Open Folder. Запустите Docker Desktop и откройте Terminal → New Terminal. Выполните по очереди

```bash
docker info --format '{{.Architecture}}'
python3 tools/validate_data.py
python3 start.py
```

Первая команда должна показать aarch64 или arm64. Вторая проверяет файлы. Третья заменяет make up, make seed и make health. Дождитесь docs=22 и domain=ok в последней строке. Python из Anaconda 3.11 подходит. В контейнере используется собственный Python 3.12. Make для этого способа не нужен. Для проверки без Make выполните `docker compose exec -T agent python checks.py`. Для остановки выполните `docker compose --profile local down`.

## Шаг 1. Подготовить компьютер

Проверенная архитектура — Linux x86-64, 2 ядра, 8 ГБ ОЗУ. Желательно от 10 ГБ свободного места. Нужны Docker с Compose v2, Make, curl, Python 3.10+ с pip и интернет для первой установки. В Windows удобнее использовать Ubuntu в WSL2 с интеграцией Docker Desktop, распаковать архив в домашнюю папку Ubuntu. На Apple Silicon скрипт выбирает пакеты Linux arm64 по архитектуре Docker. Замеры в отчёте выполнены на MacBook Air с Apple Silicon. На Mac рекомендуется папка ~/Projects/mlops_hw3.

Откройте терминал в папке с Makefile. Каждую строку выполняйте отдельно.

```bash
docker compose version
python3 -m pip --version
python3 tools/validate_data.py
```

Последняя команда должна показать 27 документов, 22 актуальных, 4 пользователя, 48 выданных сценариев. Это только проверка файлов.

## Шаг 2. Запустить и заполнить базу

```bash
make up
make seed
make health
make test
```

Первый запуск скачивает пакеты и около 491 МБ весов, создаёт .env с отдельными случайными токенами и запускает профиль local. Храните .env локально, он нужен и при повторном запуске базы. Не публикуйте его. Повторный make seed сохраняет диалоги и новые заявки, пересобирает векторы памяти из живых записей.

После seed ищите docs=22, vector=1.0, domain=ok, model=Qwen2.5-0.5B-Instruct-Q4_K_M и PASS в конце тестов. До seed число документов может быть нулём. Если запуск прервался, проверьте `docker compose --profile local logs --tail 30`, затем повторите make up. Порт 8090 должен быть свободен.

## Шаг 3. Задать вопросы

```bash
docker compose exec -T agent python cli.py 'Для Team пришёл 429 и Retry-After: 9. Когда повторять?'
docker compose exec -T agent python cli.py 'Есть ли сбой загрузки?'
docker compose exec -T agent python cli.py --remember os 'инструкции для Linux'
docker compose exec -T agent python cli.py --session two 'Для какой ОС я просил инструкции?'
docker compose exec -T agent python cli.py --update os 'Windows'
docker compose exec -T agent python cli.py --delete os
docker compose exec -T agent python cli.py --traces
```

Первый ответ должен содержать api_limits v2, второй — INC-17. Память привязана к пользователю, поэтому второй диалог видит Linux. Последняя команда создаёт results/traces-alice.html. Откройте его в браузере и раскройте строку с rid из ответа. Для другого учебного пользователя добавьте к команде клиента `--user boris`, `--user anton` или `--user olga`.

Сценарий защиты со всеми обязательными действиями находится в [DEMO.md](DEMO.md). Полный разбор эксперимента находится в [reports/REPORT.md](reports/REPORT.md).

## Шаг 4. Разобраться в проекте

| Файл | Что происходит |
|---|---|
| compose.yaml и Dockerfile | Запускаются база, API предметной области, агент и локальная LLM |
| setup.py и requirements.txt | Создаются секреты, проверяются хеши зависимостей и весов |
| schema.sql и rag.py | Загружаются документы и векторы, отбираются подходящие фрагменты |
| common.py и domain.py | Проверяются аргументы, права и состояние обращений |
| agent.py | Обрабатывается запрос и выдаётся поток текста |
| model.py и config.json | Qwen выбирает вариант ответа из нескольких фрагментов |
| checks.py и bench.py | Выполняются тесты, сценарии и нагрузка |
| grade.py и gate.py | Сводятся оценки и проверяются условия выпуска |

HTTP на 127.0.0.1:8090. У GET /health нет авторизации. Для GET /traces и POST /chat требуется Authorization Bearer с токеном из .env. Тело запроса, например `{"session":"one","key":"demo-1","text":"Покажи T100"}`. SSE выдаёт start с rid, затем text с JSON-строкой и end со статусом done или error и возможным pid. Повтор готового ответа возвращает text и end с replay. Варианты op и ограничения полей описаны в классе Turn. Интерфейс предназначен только для локального учебного стенда.

## Шаг 5. Проверить результаты и повторить эксперимент

Для пересчёта приложенных данных используйте `make check`. Команда `make release CONFIG=baseline` дополнительно проверяет критерии выпуска и ожидаемо возвращает BLOCK из-за доли ошибок при нагрузках 4 и 8. `make release CONFIG=candidate` ожидаемо завершается с BLOCK. Для независимого эксперимента с моделью выполните команды по очереди. Не запускайте одновременно два набора тестов, они используют один порт 9011 для проверки перезапуска.

```bash
make dev CONFIG=baseline
make eval CONFIG=baseline
make eval CONFIG=candidate
python3 tools/review.py
```

Каждый eval создаёт новый файл, содержит 72 попытки и не меняет основную конфигурацию. Откройте reports/check.html, сверьте ответы, заполните оценки и скачайте mac-review.csv. Для нового эксперимента сохраните его под именем reports/review.csv после резервного копирования прежнего файла. Шкала дана в reports/PLAN.md. Не переносите оценки на новые попытки без просмотра. Для новых данных сначала выполните `docker compose exec -T agent python grade.py`, выберите версию по протоколу и измерьте её производительность.

```bash
make load CONFIG=baseline CONCURRENCY=1
make load CONFIG=baseline CONCURRENCY=4
make load CONFIG=baseline CONCURRENCY=8
make release CONFIG=baseline
```

Если выбрана другая версия, замените baseline в четырёх строках. Оценивание использует последние файлы каждого типа по времени изменения. Для переключения основного клиента выполните `make switch CONFIG=candidate`, для отката — `make switch CONFIG=baseline`. Команда `make demo` проверяет оба перехода автоматически.

## Шаг 6. Остановить

`make down` останавливает окружение и сохраняет том базы. Для продолжения достаточно `make up`. **make clean удаляет том nimbus_hw3_pg вместе со всеми диалогами, памятью, трассами и созданными заявками этого проекта.** Файлы results, данные data, локальные пакеты, веса и .env остаются. Не запускайте две копии с одинаковым именем Compose на одном Docker-хосте.

## Сверка приложенных оценок

Для приложенных попыток можно сохранить личные оценки отдельно. Откройте reports/check.html, сверьте ответы и источники, отметьте проверенные строки, при расхождениях исправьте балл и поясните причину. Экспортируйте mac-review.csv. Команда `python3 tools/save_review.py ~/Downloads/mac-review.csv` создаёт reports/HUMAN_REVIEW.md и обновляет раздел 4 отчёта. Исходная оценка в reports/review.csv остаётся доступной для сравнения.
