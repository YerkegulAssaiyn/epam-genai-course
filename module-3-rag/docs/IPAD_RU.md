# Запуск с iPad через GitHub Codespaces

Codespaces — это облачный компьютер, который открывается в браузере. На iPad ничего устанавливать не нужно.

## 1. Один раз: сохрани ключ LLM в GitHub (или просто впиши его в `.env`)
1. В Safari открой **github.com/settings/codespaces**.
2. В разделе **Codespaces secrets** нажми **New secret**.
3. **Name:** `LLM_API_KEY`. **Value:** твой ключ Gemini (начинается с `AIza`).
4. В **Repository access** выбери `epam-genai-course` и нажми **Add secret**.

Теперь ключ будет подставляться в облачный компьютер сам, файл `.env` редактировать не нужно.

## 2. Создай codespace
1. Открой **github.com/YerkegulAssaiyn/epam-genai-course**.
2. Зелёная кнопка **Code** → вкладка **Codespaces** → **Create codespace on main**.
3. Откроется редактор VS Code в браузере. Около 10 минут он будет сам устанавливать библиотеки и заполнять базу — внизу в терминале бегут строки. Дождись строки **Uploaded 659 points**.

Если codespace создавался до того, как ты добавила секрет, нажми на уведомление **Reload to apply** (или пересоздай codespace).

## 3. Запусти
В терминале внизу:
```
python -m urpaq_rag.llm_client
streamlit run app.py
```
Справа внизу появится кнопка **Open in Browser** — нажми её, и чат откроется в новой вкладке. Если кнопки нет: вкладка **PORTS** рядом с терминалом → порт **8501** → значок глобуса.

Другие команды (`evaluate`, `cli`) запускай, когда чат остановлен (Ctrl+C в терминале; на iPad-клавиатуре — Control+C).

## 4. Видео
Пункт управления → удержи кнопку **записи экрана** → включи **микрофон** → начать. Покажи README на GitHub, терминал с `ingest`, чат с вопросами и `evaluate`.

## 5. В конце
github.com/codespaces → у своего codespace нажми **⋯ → Stop codespace**, чтобы не тратить бесплатные часы.
