# Week 4 Design

This folder describes the design of the Clinic Desk Agent introduced in week 4.

- [System architecture](architecture.md)
- [The reference diagram and this project](architecture-mapping.md)
- [MCP server and tools](mcp-server.md)
- [Patch register](patch-register.md)
- [Dashboard and UI security](dashboard.md)
- [Permission and error behavior](permission-and-errors.md)

## Design summary

Week 4 adds a local patch-management system around the week 3 clinic agent:

1. the agent checks the live CISA known-exploited-vulnerability catalogue;
2. creates and maintains patch tasks in a local JSON register;
3. presents tasks and threats in an interactive Prefab MCP App;
4. reads the clinic's devices, backups and next actions from the clinic app's own MCP server, and shows them on the dashboard's Clinic tab;
5. offers ready-made questions that the user picks, and loads tools only when the LLM needs them; and
6. keeps both write permission and user approval separate from model output.

The implementation lives in `patch_desk/`, `clinic_agent/`, `extension/`, and `host/`. `demo_clinic/` is a clinic app with made-up data, for trying the agent without the real one.
