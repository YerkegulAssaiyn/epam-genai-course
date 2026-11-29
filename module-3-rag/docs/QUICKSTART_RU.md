# Запуск и сдача — пошагово

Срок сдачи: **30 ноября 2026, 19:00 UTC = 1 декабря, 00:00 по Астане** (то есть до конца понедельника).

## 0. Что нужно на ноутбуке
- Python 3.10 или новее
- Docker Desktop (на Windows — с WSL 2)
- Бесплатный ключ Gemini: aistudio.google.com → Get API key → Create API key (начинается с `AIza`).

## 1. Запуск (около 20 минут, большая часть — скачивание)
Открой терминал в папке `module-3-rag`:

```bash
docker compose up -d
python -m venv .venv
.venv\Scripts\activate                 # на Mac/Linux: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
copy .env.example .env                 # на Mac/Linux: cp .env.example .env
```

Открой `.env`, вставь ключ Gemini в `LLM_API_KEY=` (блок Option A). Без Docker также убери `# ` перед `QDRANT_PATH=./qdrant_local`.

```bash
python -m urpaq_rag.llm_client         # должна прийти фраза на трёх языках
python -m urpaq_rag.ingest             # первый раз скачает модель (~470 МБ), в конце: Uploaded 659 points
python -m urpaq_rag.evaluate           # метрики поиска
streamlit run app.py                   # откроется чат в браузере
```

## 2. Проверь порог похожести
После `evaluate` в конце будет строка `Top-1 similarity: answerable min ... ; out-of-scope max ...`.
- Если `out-of-scope max` меньше `answerable min`, поставь в `.env` значение `MIN_SCORE` посередине между ними.
- Если система на нормальные вопросы отвечает «нет в материалах», уменьши `MIN_SCORE` до 0.70.

Пришли мне этот вывод — помогу выбрать значение.

## 3. Видео (2–3 минуты, запись экрана со звуком)
Записать можно через Xbox Game Bar (Win+G) или OBS. Говорить можно на английском — ниже план со словами.

| Время | Что показать | Что сказать |
|---|---|---|
| 0:00–0:20 | README на GitHub | "This is Urpaq Assistant — a RAG system that answers questions about my school's tracks and lessons in Russian, Kazakh and English, using only our real lesson guides." |
| 0:20–0:40 | Папка `data/raw/pdf` и одна методичка | "The dataset is five real track guides — Web development, Game Dev and AI creativity, in Russian and Kazakh: 86 lessons, 142 pages." |
| 0:40–1:00 | Терминал: `docker compose up -d`, дашборд Qdrant `localhost:6333/dashboard` | "Qdrant runs locally in Docker. Here is the collection: 659 chunks, vectors of size 384, with metadata — track, lesson, section, page." |
| 1:00–1:20 | Терминал: `python -m urpaq_rag.ingest` | "The ingest script parses each PDF into lessons and sections — video script, task, test, summary, homework — and embeds them with the multilingual E5 model." |
| 1:20–1:30 | Терминал: `python -m urpaq_rag.llm_client` | "This is the LLM client — a simple request and response." |
| 1:30–2:30 | Streamlit: 3–4 вопроса — RU «Что нужно, чтобы получить сертификат по веб-разработке?», KK «Массив деген не?», EN «How do I add sound and music to a Scratch game?», вне темы «Как приготовить бешбармак?» | "The question is expanded, embedded, and the closest chunks are found — here are the track, lesson, page and similarity. The LLM answers only from them, with sources. An English question finds the Russian guide. And for an off-topic question the system honestly says the guides don't cover it." |
| 2:30–2:50 | `python -m urpaq_rag.evaluate` | "Finally, a retrieval evaluation on 25 labelled test questions — this is my baseline for Module 4." |

Загрузи видео на YouTube как «Доступ по ссылке» (Unlisted) или на Google Drive с доступом по ссылке. Ссылку вставь в начало `README.md`.

## 4. Сдача
1. Залей папку в репозиторий `epam-genai-course` (проверь, что файл `.env` с ключом НЕ попал в репозиторий — он указан в `.gitignore`).
2. Помни: репозиторий публичный, значит методички в `data/raw/pdf` будут видны всем. Если не хочешь этого — сделай репозиторий приватным и дай доступ ментору (в задании разрешено «public or shared»).
3. Заполни `Module_3_RAG_Yerkegul_Assaiyn.txt` (ссылка на видео) и загрузи его на платформу → **Upload your assignment** → **Submit**. Попытка только одна, поэтому сначала открой обе ссылки в режиме инкогнито.
