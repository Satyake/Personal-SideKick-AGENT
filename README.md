# Sidekick Personal Co-worker

Sidekick is a LangGraph-powered assistant that can browse the web, search online, query Wikipedia, run Python code, and work with local files. It uses a worker/evaluator loop: the worker tries to complete the task, and the evaluator checks whether the response meets the success criteria before returning the final result.

<p align="center">
  <img src="./Screenshot%202026-04-26%20171006.jpg" alt="Sidekick Gradio interface showing a web-search task" width="900">
</p>

## Features

- Gradio chat interface for interactive task requests
- LangGraph state machine with worker, tools, and evaluator nodes
- Playwright browser tools for navigating and reading web pages
- Serper web search integration
- Wikipedia lookup tool
- Python REPL tool for calculations and quick code execution
- File-management tools scoped to a local sandbox directory
- In-memory conversation checkpointing with `MemorySaver`

## Project Files

```text
Sidekick/
├── sidekick.ipynb                       # Notebook version of the app
├── sidekick.py                          # Core LangGraph Sidekick class
├── sidekick_tools.py                    # Browser, search, file, Python, and Wikipedia tools
├── Screenshot 2026-04-26 171006.jpg     # App screenshot used above
└── __init__.py
```

## Setup

Create and activate a Python environment, then install the required packages:

```bash
pip install gradio langgraph langchain-openai langchain-community langchain-experimental python-dotenv playwright wikipedia requests
playwright install chromium
```

Create a `.env` file in the project root with your API keys:

```env
OPENAI_API_KEY="your-openai-api-key"
SERPER_API_KEY="your-serper-api-key"
```

Do not commit your `.env` file to GitHub.

## Running

Open and run:

```text
Sidekick/sidekick.ipynb
```

Run the notebook cells from top to bottom. The Gradio app will start locally and print a URL such as:

```text
http://127.0.0.1:7860
```

## How It Works

The `Sidekick` class builds a LangGraph workflow with three main nodes:

- `worker`: calls the LLM with the current task and available tools
- `tools`: executes tool calls through `ToolNode`
- `evaluator`: checks whether the worker response satisfies the success criteria

If the evaluator decides the success criteria are not met, the graph loops back to the worker with feedback. If the criteria are met, or if more user input is needed, the graph ends and returns the conversation to the Gradio UI.

```mermaid
flowchart TD
    A[User enters request and success criteria] --> B[Gradio process_message]
    B --> C[Sidekick.run_superstep]
    C --> D[Create LangGraph state]
    D --> E[Worker LLM]

    E --> F{Tool calls?}
    F -- Yes --> G[ToolNode runs tools]
    G --> E
    F -- No --> H[Evaluator LLM]

    H --> I{Success criteria met?}
    I -- Yes --> K[Return answer to chat]
    I -- No --> J{Need user input?}
    J -- Yes --> K
    J -- No --> L[Add evaluator feedback]
    L --> E

    K --> M[Update Gradio chatbot]
```

## Logic Flow

1. The user sends a request and optional success criteria from the Gradio UI.
2. `run_superstep()` creates the LangGraph state with the user message, success criteria, and status flags.
3. The worker model decides whether it can answer directly or needs to call tools.
4. If tools are needed, `ToolNode` runs browser, search, file, Python, or Wikipedia tools, then returns control to the worker.
5. When the worker produces an answer, the evaluator model checks it against the success criteria.
6. If the answer passes, the response is shown in the chat.
7. If the answer does not pass, evaluator feedback is added and the worker tries again.
8. If the evaluator thinks more information is needed from the user, the graph stops and returns that request to the chat.

## Example Prompts

```text
Get me some headlines from CNN
```

```text
Research LangGraph and summarize the core ideas
```

```text
Use Python to calculate the monthly payment for a $500,000 loan at 6.5% over 30 years
```

## Notes

- The browser launches through Playwright, so a Chromium window may open while the assistant works.
- File tools are scoped to a `sandbox` directory.
- The notebook writes `sidekick.py` and `sidekick_tools.py`, so rerun the notebook cells in order after making changes.
