# eva_dec2026

## Week 4

[week4/README.md](week4/README.md): the Clinic Desk Agent. The week 3 agent is now the client of its own MCP server. It finds the exploited vulnerabilities in a clinic's software (live data), saves update tasks in a local file after asking for approval, and shows everything on an interactive Prefab dashboard. The README lists the tools and says how to run it.

[week4/logs](week4/logs): the example runs with every LLM call, tool call and result. [week4/docs/test-output.txt](week4/docs/test-output.txt): the output of all tests. [week4/docs/demo-script.md](week4/docs/demo-script.md): what to show in the video.

## Week 3

[week3/README.md](week3/README.md): the Clinic Compliance Agent. It's an agentic Chrome extension with a Python agent behind it, reached through native messaging. Gemini runs in a loop with ten custom tools, the side panel shows every tool call and result, and a separate LLM console window shows every raw request to Gemini and every response, live. The README also says which tools the agent used in each example.

[week3/logs](week3/logs): the example conversations, with every LLM call, tool call and result, and the raw LLM trace.

[week3/docs/demo-script.md](week3/docs/demo-script.md): what to show in the video; [week3/docs/voiceover-script.md](week3/docs/voiceover-script.md): what to say, scene by scene.

## Week 2

[week2/README.md](week2/README.md): what was built and how to run it. [week2/requirements.md](week2/requirements.md): the brief, decisions, schema and results table.

[week2/results](week2/results): LLM structured-output benchmark results (20 tasks, Gemini 2.5 Flash and Llama 3.2 3B via Ollama).

[week2/tasks](week2/tasks): the 20 benchmark tasks (fictional demo patients) with expected issue codes and actions.

[week2/screenshots](week2/screenshots): the Records Sidebar streaming the JSON reply from Ollama (llama3.2:3b), and the checked result.

[week2/demo-streaming.md](week2/demo-streaming.md): how to run and record the streaming demo.

[week2/demo-script.md](week2/demo-script.md): scene-by-scene voiceover script for the recording.
