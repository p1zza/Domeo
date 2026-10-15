# llm_api — GigaChat Proxy API

Сервис `llm_api` работает поверх **GigaChat Proxy** (OpenAI-совместимый прокси,
`https://giga-proxy.ctflab.local`) и сам предоставляет OpenAI-совместимый API.
Любые библиотеки и SDK, работающие с OpenAI API, поддерживаются — достаточно
поменять `base_url` и `api_key`.

## Конфигурация (переменные окружения)

| Переменная        | Значение по умолчанию              | Описание                                        |
| ----------------- | ---------------------------------- | ----------------------------------------------- |
| `GIGA_PROXY_URL`  | `https://giga-proxy.ctflab.local`  | Base URL вышестоящего GigaChat прокси           |
| `GIGA_API_KEY`    | `sk-t1cmEvMIHz_R3np7RACQtw`        | API-ключ прокси (`Authorization: Bearer ...`)   |
| `GIGA_MODEL`      | `GigaChat-2-Pro`                   | Модель по умолчанию                             |
| `GIGA_VERIFY_SSL` | `false`                            | Проверка TLS-сертификата прокси (самоподписанный) |

## Эндпоинты

| Эндпоинт                    | Метод |   Ключ   | Назначение                           |
| --------------------------- | :---: | :------: | ------------------------------------ |
| `/health/liveliness`        |  GET  | не нужен | Проверка работоспособности           |
| `/v1/models`                |  GET  |  нужен   | Список доступных моделей             |
| `/v1/chat/completions`      | POST  |  нужен   | Диалог с моделью (есть `stream`)     |
| `/v1/completions`           | POST  |  нужен   | Дополнение текста                    |
| `/v1/embeddings`            | POST  |  нужен   | Эмбеддинги                           |
| `/v1/messages/count_tokens` | POST  |  нужен   | Подсчёт токенов без вызова модели    |
| `/v1/images/generations`    | POST  |  нужен   | Генерация изображений                |
| `/v1/audio/transcriptions`  | POST  |  нужен   | Распознавание речи (multipart)       |
| `/v1/audio/speech`          | POST  |  нужен   | Синтез речи (возвращает аудиофайл)   |

Аутентификация: `Authorization: Bearer <токен>` — принимается токен CTF
(проверяется через Auth Service) либо API-ключ прокси.

## Примеры

```bash
export LLM_URL="http://localhost:5007"
export API_KEY="sk-t1cmEvMIHz_R3np7RACQtw"

curl -s "$LLM_URL/health/liveliness"

curl -s -X POST "$LLM_URL/v1/chat/completions" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"GigaChat-2-Pro","messages":[{"role":"user","content":"Привет!"}],"max_tokens":100}'
```

Python (OpenAI SDK):

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:5007/v1", api_key="sk-t1cmEvMIHz_R3np7RACQtw")
resp = client.chat.completions.create(
    model="GigaChat-2-Pro",
    messages=[{"role": "user", "content": "Привет!"}],
)
print(resp.choices[0].message.content)
```

## Отказоустойчивость

Если GigaChat Proxy недоступен, веб-форма `/generate`, `/v1/chat/completions`
и `/v1/completions` автоматически падают на локальный генератор ответов
(сохраняется в том числе уязвимость prompt-injection для CTF-сценария).
`/v1/models` при недоступности прокси возвращает список из одной модели
`GIGA_MODEL`. Остальные эндпоинты возвращают `502` с JSON-ошибкой.
