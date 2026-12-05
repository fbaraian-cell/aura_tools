# aura-tools

Small, tested building blocks for a personal voice assistant, taken from **Aura**, the assistant in the Faisal AI project
(a local-first desktop assistant for Windows). English and Arabic.

## What's inside

**`aura_tools.web_search`** — real web search that never runs without the user's yes.
- Recognises requests like "search for …", "search deeply for …", "ابحث عن …", "ابحث بعمق عن …".
- *Quick*: DuckDuckGo's lite page + a local [Ollama](https://ollama.com) model writes a short answer from the results only, with its sources. Only the search words leave the computer.
- *Deep*: the Claude Code CLI with only `WebSearch` and `WebFetch` allowed, no MCP servers, fresh session.
- Honest User-Agent; a bot check is treated as "no results", never worked around.

```python
from aura_tools import web_search

def approve(kind, query):
    return input(f"Search the web ({kind}) for '{query}'? [y/n] ") == "y"

print(web_search.search("search for the gold price today", approve, model="qwen3:8b"))
```

**`aura_tools.notify`** — let the assistant message its owner, and only its owner, by email (SMTP app password) or
WhatsApp (CallMeBot). Recipients come only from a local settings file, never from messages, pages or model output.
Daily cap; the log never stores message text.

```python
from pathlib import Path
from aura_tools.notify import Notifier

Notifier(Path("settings.json")).send("Your search is done.", "whatsapp")
```

See the docstring in `aura_tools/notify.py` for the settings file format. Keep that file out of version control.

## Tests

```
pip install -e .[test]
pytest
```

## Licence

MIT
