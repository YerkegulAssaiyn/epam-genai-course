# 🌦️📰 Multi-Agent Weather & News Assistant

A Streamlit chat application that answers questions about **current weather** and the **latest news**.
A custom **agent orchestrator** understands each question, routes it to specialist agents, and those
agents get their data from **MCP (Model Context Protocol) servers**. The app works **without any API keys**.

> EPAM GenAI for Software Development · Module 5: AI Copilots and Agents · Practical Task 1

---

## ✨ Features

| Requirement | How it is implemented |
|---|---|
| Weather questions ("What's the weather in [city]?", "Will it rain tomorrow in [location]?") | `WeatherAgent` → **Open-Meteo MCP server** (`get_weather`) |
| News questions ("What are the latest headlines?", "News about [topic]") | `NewsAgent` → **News MCP server** (`get_top_headlines`, `search_news`) |
| Agent orchestration (weather vs news vs both) | `Orchestrator` parses intent and entities, then delegates to one or both agents and combines the answers |
| MCP for tool integration | Both data sources are standalone MCP servers (stdio transport) called with the official `mcp` Python SDK |
| Multi-turn conversation and follow-ups | Short-term memory: *"Weather in Berlin"* → *"and tomorrow?"* → *"what about Rome?"* |
| Asks follow-up questions | *"Will it rain tomorrow?"* → *"Which city should I check?"* → *"Almaty"* |
| Error handling and fallbacks | Unknown city → clarifying question; source down → backup feed; MCP server down → in-process fallback; clear error messages |
| Response caching (optional) | TTL cache in the tool gateway (weather 10 min, news 5 min) |
| No API keys | Open-Meteo plus public RSS feeds (Google News, BBC, Bing) |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U[User] -->|chat| UI[Streamlit UI<br/>app.py]
    UI --> O[Orchestrator agent<br/>intent + memory + routing]
    O -->|weather intent| W[WeatherAgent]
    O -->|news intent| N[NewsAgent]
    W --> G[ToolGateway<br/>cache · audit log · least privilege · fallback]
    N --> G
    G -->|MCP stdio| WS[(Open-Meteo MCP server<br/>search_location, get_weather)]
    G -->|MCP stdio| NS[(News MCP server<br/>get_top_headlines, search_news)]
    WS --> OM[Open-Meteo API]
    NS --> RSS[Google News RSS<br/>fallback: BBC / Bing RSS]
```

### How one request flows (the PPALE loop from Module 5)

| Step | What the orchestrator does |
|---|---|
| **Perceive** | `agents/intent.py` extracts intents (weather / news / both), city, news topic, day(s) ("tomorrow", "Friday", "this weekend", "next 3 days") and focus (rain / snow / temperature / wind) |
| **Plan** | Fills in missing details from memory (last city or topic), recognises follow-ups and answers to its own questions, and picks the agents to call |
| **Act** | Calls `WeatherAgent` and/or `NewsAgent`. They call MCP tools through the `ToolGateway` |
| **Learn** | Updates short-term memory: last city, topic, intents, days and any pending question |
| **Evaluate** | Turns failures into a clarifying question (unknown or missing city) or a friendly error. Every tool call is written to the audit log and shown in the **Agent trace** |

### Agent building blocks (Topic 2)

- **Profile ("system prompt")**: each agent has an `AgentProfile` with role, goal, allowed tools and constraints. You can see them in the sidebar under **Agent profiles**.
- **Memory**: `ConversationMemory` is session-scoped short-term memory. A TTL cache keeps tool results.
- **Planning**: reactive, rule-based routing, with a clarification step when information is missing.
- **Tools and security**: `ScopedGateway` gives each agent only the MCP servers it needs (WeatherAgent cannot call the news server). Every call is timed and recorded.

---

## 🚀 Quick start

**Requirements:** Python **3.10+** and internet access. No API keys and no Node.js are needed.

### Windows (PowerShell)
```powershell
cd weather_news_agent
python -m venv .venv
.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
streamlit run app.py
```

### macOS / Linux
```bash
cd weather_news_agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens at **http://localhost:8501**. In the sidebar, click **Check server status**. Both MCP servers
should show ✓ with their tool lists.

> The MCP servers are started automatically by the app (stdio transport, using the same Python interpreter).
> You do not need to run them manually.

---

## 💬 Usage examples

| You type | What happens |
|---|---|
| `What's the weather in Astana?` | Current conditions with metrics, plus a 7-day forecast table |
| `Will it rain tomorrow in London?` | A yes / possibly / unlikely answer with probability and mm |
| `and on Friday?` | Follow-up that reuses London |
| `what about Paris, France?` | Follow-up with a new city (the country hint helps pick the right Paris) |
| `Weather in Tokyo this weekend` | Saturday and Sunday forecast |
| `Will it snow in Astana this week?` | Snow verdict for each of the next 7 days |
| `What are the latest headlines?` | Top 5 headlines with source, time and link |
| `News about artificial intelligence` | Topic search |
| `how about football?` | Follow-up news topic |
| `Weather in Paris and the latest news` | **Both** agents answer in one turn |
| `Will it rain tomorrow?` → `Almaty` | The agent asks which city, then answers |
| `weather in Atlantis` | Friendly "couldn't find that place" with a tip |

Turn on **Show agent trace** in the sidebar to see the intent, entities, routing decision and every MCP call
(via MCP, cache or fallback, with latency).

---

## 🔌 MCP servers

Configured in `mcp_config/servers.json` (same `mcpServers` format as Claude Desktop and other MCP clients):

| Server | File | Tools | Data source |
|---|---|---|---|
| `weather` | `mcp_servers/weather_server.py` | `search_location(name)`, `get_weather(city, days=7)` | Open-Meteo Geocoding + Forecast API (free, no key) |
| `news` | `mcp_servers/news_server.py` | `get_top_headlines(limit=5)`, `search_news(topic, limit=5)` | Google News RSS. Fallback: BBC News RSS (headlines) and Bing News RSS (search) |

Run a server on its own (it speaks MCP over stdin/stdout):
```bash
python mcp_servers/weather_server.py
python mcp_servers/news_server.py
```
Because they are standard MCP servers, they can also be added to any MCP client (for example Claude Desktop or MCP Inspector).

---

## 🛡️ Error handling and fallbacks

1. **Unknown or ambiguous city**: the agent asks the user to check the spelling or add a country (`Paris, France`).
2. **Missing city**: the agent asks *"Which city?"* and remembers the original question (day and rain/snow focus).
3. **News source unavailable**: the server automatically tries a backup feed (Google → BBC or Bing). The UI says so.
4. **MCP server cannot start or crashes**: `ToolGateway` calls the same function in-process, so the user still gets
   an answer. The caption shows *"direct fallback (MCP server unavailable)"*.
5. **Network failure**: a clear message instead of a stack trace.
6. **Timeouts**: HTTP requests 10 s, an MCP call 25 s.

---

## 🧭 Design decisions and assumptions

- **News source: Google News RSS instead of TheNews API, GNews or NewsAPI.** All three suggested services require
  signing up for an API token (TheNewsAPI's docs list `api_token` as required on every endpoint). That conflicts with
  the success criterion *"work without requiring any API keys"*. Public RSS feeds need no key, so I wrapped them in my own MCP server
  with the same kind of interface (`get_top_headlines`, `search_news`).
- **Open-Meteo MCP server written in Python.** Instead of a third-party (often Node.js) package, a small Python MCP
  server wraps the Open-Meteo API. The whole project then runs with one `pip install`. It is a standard MCP server, so it can be
  swapped for another Open-Meteo MCP server in `servers.json`, with a small change to the tool names in `WeatherAgent`.
- **Custom orchestrator (no LLM).** Routing uses deterministic, rule-based NLU, so it needs no key, is fast, can be tested
  (27 unit tests) and always behaves the same. The trade-off is that unusual phrasings may not be understood (see Limitations).
  An LLM-based intent classifier could be added behind the same `parse()` interface.
- **One short-lived MCP session per tool call.** This works simply and reliably with Streamlit's re-run model. Latency is about 0.5–1 s per call,
  and the TTL cache softens it.
- **`mcp<2` is pinned.** MCP Python SDK 2.x renamed `FastMCP`, and the code targets the stable 1.x API.

## ⚠️ Limitations

- English questions only. The rule-based parser handles common phrasings, but not every possible wording.
- The forecast covers up to 7 days. Temperatures are in °C and wind in km/h.
- News summaries depend on the feed. Google News RSS often gives only a headline and source.
- Memory is per browser session and is cleared on reload or with **Clear conversation**.

---

## 🧪 Tests

```bash
python -m pytest -q
```
27 offline tests cover intent parsing, routing, follow-ups, clarifying questions, least privilege, caching, RSS parsing
and the Open-Meteo response mapping (mocked HTTP).

---

## 📁 Project structure

```
weather_news_agent/
├── app.py                    # Streamlit UI (chat, weather cards, news list, sidebar, agent trace)
├── agents/
│   ├── orchestrator.py       # Orchestrator agent: PPALE loop, routing, conversation memory
│   ├── intent.py             # Rule-based NLU: intents, city, topic, days, follow-ups
│   ├── weather_agent.py      # WeatherAgent (profile + answer composition)
│   ├── news_agent.py         # NewsAgent
│   ├── base.py               # AgentProfile, AgentResponse, ScopedGateway (least privilege)
│   └── mcp_client.py         # MCP stdio client + ToolGateway (cache, audit log, fallback)
├── mcp_config/
│   └── servers.json          # MCP server configuration
├── mcp_servers/
│   ├── weather_server.py     # Open-Meteo MCP server
│   └── news_server.py        # RSS News MCP server
├── tests/
│   └── test_agents.py
├── requirements.txt
├── video_link.txt
└── README.md
```

## 🎥 Demo video

[Watch the demo video](https://drive.google.com/file/d/1M-y_AfGva_ORcZx7CLU6k9AK3a-JbRci/view?usp=sharing) (also in `video_link.txt`).
