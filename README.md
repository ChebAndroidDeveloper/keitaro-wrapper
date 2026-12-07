# Обёртка над Keitaro

![CI](https://github.com/ChebAndroidDeveloper/keitaro-wrapper/actions/workflows/ci.yml/badge.svg)

Веб-приложение и API-обёртка над Keitaro Admin API на FastAPI, SQLAlchemy и Alembic с интерфейсом на HTML и JavaScript. Подходит как для работы в офлайн-деморежиме, так и с реальным трекером Keitaro.

- **Создание кампании.** Указываешь название, код страны и оффер, выбираешь домен, группу и источник. Первый поток отправляет посетителей из выбранной страны на Google, второй направляет остальных на оффер.
- **Редактор кампании.** Загружаешь потоки, добавляешь или убираешь офферы. Изменения остаются в черновике, пока не нажмёшь «Опубликовать». Убранный оффер можно вернуть из архива. Если закрепить долю одного оффера, остаток распределится между остальными.
- **Контроль конфликтов и безопасность.** Перед публикацией проверяется `remote_signature` потока: если офферы успели изменить напрямую в Keitaro, публикация блокируется с `HTTP 409`, чтобы не перетереть чужие правки. Запросы сериализуются через `Lock`, а cross-origin `POST`-запросы отклоняются.

## Как запустить

Открой терминал в папке проекта. Создай окружение, установи зависимости, примени миграции Alembic и запусти приложение.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Linux / macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Открой [http://127.0.0.1:8000](http://127.0.0.1:8000). Демо работает без доступа к Keitaro. Попробуй создать кампанию с кодом `AU`, а потом добавь ещё два оффера. В черновике появятся доли 34%, 33% и 33%. Нажми «Опубликовать», чтобы сохранить их в демо-трекере.

## Как подключить Keitaro

В том же терминале задай переменные окружения (пример переменных есть в `.env.example`):

| Переменная | Значение |
| --- | --- |
| `TRACKER_MODE` | `live` |
| `KEITARO_URL` | Базовый адрес трекера без `/admin` |
| `KEITARO_API_KEY` | Ключ [Keitaro Admin API](https://admin-api.docs.keitaro.io/) |
| `DATABASE_URL` | Отдельная база для редактора, например `sqlite:///keitaro-test.db` |

После этого повтори команды миграции и запуска из раздела выше.

В режиме интеграции с реальным трекером поддержаны создание кампании, отмена черновика, а также удаление и возврат оффера через публикацию; перерасчёт долей между несколькими офферами покрыт локальными тестами в `test_workflow.py`.

## Тесты

Для запуска тестов установи `pytest` в `.venv` и выполни проверку:

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
```

**Linux / macOS**

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q
```
