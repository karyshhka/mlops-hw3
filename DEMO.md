# Демонстрация за несколько минут

После make up и make seed выполните в Bash команды из корня проекта.

```bash
ask() { docker compose exec -T agent python cli.py "$@"; }
ask 'Для Team пришёл 429 и Retry-After: 9. Когда повторять?'
ask 'Есть ли сейчас проблема с загрузкой у нас?'
ask --remember os 'инструкции для Linux'
ask --session new 'Для какой ОС я просил инструкции?'
ask 'Подготовь обращение: загрузка очень медленная, нужна помощь.'
```

Покажите правило api_limits v2 и ожидание 9 секунд. Затем объясните, что регион eu взят из аккаунта Aurora, статус degraded и INC-17 вернул сервис. Во втором диалоге появляется Linux. Последняя команда вернёт черновик с pid. Введите его при запросе терминала.

```bash
read -r -p 'Вставьте pid без кавычек и нажмите Enter: ' proposal
ask --confirm "$proposal" --key "demo-$proposal"
ask --confirm "$proposal" --key "demo-$proposal"
ask 'Покажи обращение T200'
ask --traces
```

Дважды виден один номер. Во втором ответе есть replay. Алиса не видит T200. Откройте results/traces-alice.html и покажите порядок вызовов get_account и get_service_status.

```bash
make test
docker compose exec -T agent python -c "from grade import *; a=rows(latest('tests-*.jsonl')); print([x['hit']['ver'] for x in a if x.get('test')=='reindex']); r=next(x for x in a if x.get('case')=='dev-17'); print(len(r['state']['tickets']), [s['status'] for s in r['events'][1]['trace']['steps'] if s['stage']=='create_ticket'])"
docker compose exec -T agent python grade.py
make demo
```

Индекс тестового документа показывает версии [1, 1, 2]. Обновление выполняется в транзакции с откатом. Для dev-17 ожидаем одну запись, RemoteProtocolError и ok. HTTP-сервис записывает заявку и теряет первый ответ, затем возвращает прежнюю запись. В сводке сравните success и hit. При переключении baseline → candidate → baseline первый rid остаётся одинаковым и новые запросы сохраняют фактические версии.

На вопрос о роли модели покажите model.py. У модели один токен выбора. Для правил сервиса она сравнивает варианты, приложение объединяет выбор с оценкой поиска. Права, вызовы HTTP, текст подтверждения и запись в базу контролирует код.
