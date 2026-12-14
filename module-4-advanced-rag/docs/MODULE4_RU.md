# Module 4: как запустить на iPad (Codespace)

## Один раз: подготовка

1. Открой свой Codespace на github.com: **Code → Codespaces** → твой codespace.
2. В терминале выполни:
   ```bash
   cd /workspaces/epam-genai-course
   git pull
   bash module-4-advanced-rag/setup_codespace.sh
   ```
   - Скрипт ставит пакеты и создаёт `.env`. Ключ Groq он копирует из Module 3.
   - Потом скрипт строит базу. В конце должно быть **659 points**.
   - Если Streamlit от Module 3 ещё запущен, это не мешает: у Module 4 своя папка базы.

## Замер (benchmark)

```bash
cd /workspaces/epam-genai-course/module-4-advanced-rag
python -m urpaq_rag.benchmark --label "Run 1: baseline and iterations"
```

- Первый запуск идёт около 10–12 минут. Скрипт около 250 раз спрашивает Groq, а бесплатный план даёт
  30 запросов в минуту. Следующие запуски проходят за 2–3 минуты: ответы сохраняются в кэш.
- В конце скрипт печатает таблицы и сам дописывает их в `REPORT.md`.

## Отправить результаты на GitHub

```bash
cd /workspaces/epam-genai-course
git add module-4-advanced-rag
git commit -m "Benchmark run 1"
git push
```

## Чат

```bash
cd /workspaces/epam-genai-course/module-4-advanced-rag
streamlit run app.py
```

Слева в меню можно выбрать систему: `baseline` (Module 3) или `v4_graph_tuned` (итоговая улучшенная).
