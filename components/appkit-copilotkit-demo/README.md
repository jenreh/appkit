# appkit-copilotkit-demo

Demo agents and pages for [appkit-copilotkit](https://github.com/jenreh/appkit-copilotkit). The AppKit app shows them at `/examples/copilotkit`. The package is part of this workspace only and is not published to PyPI.

## Demos

| Folder | Agent id | Shows |
| --- | --- | --- |
| `todos` | `default` | Backend tools, a frontend tool, an approval, page context, shared state |
| `route_planner` | `route_planner` | A shared trip on a map that both the agent and the page change |
| `sales_dashboard` | `sales_dashboard` | A dashboard as shared state, and chat cards built in Python |
| `generative_ui` | `ui_designer` | Cards of `mn.*` components that the agent designs itself |
| `a2ui` | `a2ui_designer` | A2UI surfaces that appear while the agent writes them |

## Structure

```text
appkit_copilotkit_demo/
├── catalog.py          the demos in tab order
├── setup.py            register_demo_agents()
├── pages.py            page contents, load events, stylesheet
├── shared/             model, threads, run status, chat sidebar
└── <demo>/
    ├── agent.py        agent, tools and registration
    ├── state.py        Reflex state of the tab
    ├── ui.py           components of the tab
    └── ...             domain modules, such as trip.py or data.py
```

Imports go in one direction: `ui` → `state` → `agent` → domain modules. A demo may use `shared`, but never another demo. `tests/test_demo_architecture.py` checks this.

## Use in an app

```python
from appkit_copilotkit_demo.pages import STYLESHEET, demos_page, load_demos
from appkit_copilotkit_demo.setup import register_demo_agents

register_demo_agents(agent_registry(), copilotkit_config())  # before the router
app = rx.App(stylesheets=[STYLESHEET])
```

The app puts `demos_page()` on a page that requires a login, with `on_load=load_demos()`. See [`appkit_demo/pages/copilotkit_demo.py`](../../appkit_demo/pages/copilotkit_demo.py).

The agents use the model `openrouter-free` (`MODEL_ID` in `shared/model.py`) from the model table of `appkit-assistant`. It must be active and have an API key. An agent `ui_designer` or `a2ui_designer` in the configuration replaces the built-in one.

## Add a demo

1. Create a folder with `agent.py` and `ui.py`, plus `state.py` if the page has state.
2. Add a `Demo` entry to `DEMOS` in `catalog.py`. This registers the agent and adds the tab.

## Tests

```bash
uv run pytest -c pyproject.toml components/appkit-copilotkit-demo/tests
```
