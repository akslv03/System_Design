# Архитектура

Целевая система разделяет **горячий путь** (классификация и маршрутизация, ориентир ≤ 500 мс) и **холодный путь** (retrieval + черновик, асинхронно). Модель не принимает решение «закрыть тикет»: это делает детерминированная политика. PoC повторяет тот же конвейер в одном процессе.

## Компоненты

| Компонент | Роль | Sync / async |
|---|---|---|
| Channel adapters | Чат, email, веб-форма, мобильное приложение → единый `Ticket` | ingest (async queue) |
| PII redactor | Маскирует email, телефон, карту, паспорт **до** моделей и внешних API | sync, hot |
| Intent classifier | Типовая тема обращения | sync, hot |
| Risk / injection rules | Safety-гейт, не LLM | sync, hot |
| Incident counter | Похожие тикеты за окно (Redis) → режим инцидента | sync, hot |
| Router / policy | `auto_reply` / `suggest` / `escalate` + очередь навыков | sync, hot |
| Audit log | Append-only запись решения | sync write, async ship |
| Retriever | KB + похожие тикеты (lexical + embeddings) | async |
| Draft generator | Сначала шаблон; LLM только если шаблона нет | async |
| Output guards | Groundedness, запрет действий («возврат одобрен») | async |
| Ticketing / CRM | Источник истины по статусу, SLA, назначению | integration |
| Operator workspace | Черновик, причина решения, кнопки accept/edit/reject | human |
| Cost / rate limiter | Бюджет LLM, circuit breaker | control plane |

## Поток данных

```mermaid
flowchart TD
  channels[Каналы: chat / email / web / app] --> ingest[Ingest + normalize]
  ingest --> queue[Очередь тикетов]
  queue --> pii[PII redact]
  pii --> hot[Intent + risk + injection]
  hot --> policy{Policy}
  policy -->|auto_reply или suggest| asyncQ[Очередь генерации]
  policy -->|escalate| agentQ[Очередь оператора]
  hot --> audit[(Audit log)]
  policy --> audit
  asyncQ --> retrieve[KB / similar tickets]
  retrieve --> draft[Template или LLM]
  draft --> guard[Output guards]
  guard -->|auto и guard ok| user[Ответ пользователю]
  guard -->|suggest| agentQ
  guard -->|guard fail| agentQ
  agentQ --> human[Оператор]
  human --> user
  human --> feedback[Accept / edit / reject]
  feedback --> audit
```

## Синхронное и асинхронное

Горячий путь после ingest: валидация → PII → intent/risk → policy → запись аудита → ack в тикетницу (назначение очереди, SLA-класс). Сюда **не** входит LLM: при 200k тикетов/день и пике 10–20k / 10 мин это и latency, и стоимость, и точка отказа.

Холодный путь: retrieval → шаблон или LLM → guards → отправка или карточка оператору. Допустим секунды. На инциденте генерация уникальных ответов отключается: один playbook на кластер тикетов.

Стыковка двух путей: на горячем политика помечает тикет лишь кандидатом в `auto_reply` — отправить ответ можно только после холодного, потому что нужны опора в KB, черновик и guards. Иначе требование «нет ответа без retrieval» противоречило бы асинхронности поиска. Поэтому даже в лучшем случае пользователь получает auto-ответ через секунды; за 500 мс он получает ack и правильную очередь.

## Хранилища

- **Тикетница** (уже есть) — статус, канал, SLA.
- **Audit** — object storage + OLAP; решение, версии правил/модели, KB id, кто подтвердил. Текст тикета (даже redacted) в журнал не пишем: меньше храним — меньше поверхность утечки; текст при необходимости поднимается из тикетницы по `ticket_id`.
- **KB** — CMS + поисковый индекс (OpenSearch / pgvector).
- **Redis** — счётчики всплесков, rate limit, circuit breaker LLM.
- **Gold/labels** — разметка и feedback операторов; не online feature store.

## Интеграции

- Каналы и тикетница: вход и выход.
- Status page / инцидент-менеджмент: флаг «идёт инцидент» для роутера.
- LLM API: только холодный путь, только redacted текст + retrieved chunks.
- Биллинг/учётные системы: **не** вызываются моделью. Возврат, бан, удаление аккаунта — действия оператора или отдельных сервисов с правами.

## Человек в контуре

- `escalate` — оператор отвечает сам; система может позже добавить саммари (не в PoC).
- `suggest` — черновик в карточке, отправка только после accept.
- `auto_reply` — узкие FAQ; 2–5% на QA-выборку.
- Feedback accept/edit/reject — основной источник доразметки.

## Запасные пути

| Отказ | Поведение |
|---|---|
| LLM API / budget | Только шаблоны; нет шаблона → `suggest` или `escalate` |
| Classifier | Keyword-fallback; default `escalate` |
| Retriever | Не генерировать «из головы» → `escalate` |
| PII service | Считать тикет чувствительным → не звать внешний LLM |
| Пик 10–20k / 10 мин | Горячий путь масштабируется горизонтально; LLM-очередь shed'ится; инцидент-кластер + playbook |

PoC мапит это на один пайплайн: см. `src/ticket_assist/pipeline.py`. Флаг `--llm-down` — деградация без провайдера.
