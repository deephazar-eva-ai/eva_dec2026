# Switch from the demo clinic to the real clinic app

Settings only: no code changes. Allow about 15 minutes. That is an estimate, and the agent has not yet been tried in the panel with the real app.

"Real" means the real program, `dataprotection-onprem`, with its development clinic.

## Where it stands (1 January 2027)

- [x] The clinic app runs at `http://127.0.0.1:8790`, and `/mcp` answers: it refuses a call without a token, as it should.
- [x] `.env` has the real app's address and token, and only the file's owner can read the file.
- [x] The agent's MCP client connects with that token, and all eight clinic tools answer. This was without the panel and the LLM.
- [ ] The address in the panel's Settings (step 4).
- [ ] Try it (step 5).

## Steps

| Step | Time |
|---|---|
| 1. Start the clinic app | 2–5 min |
| 2. Make a token | 3 min |
| 3. Put it into `.env` | 1 min |
| 4. Change the panel's Settings | 1 min |
| 5. Try it | 5 min |

**1. Start the clinic app.** Leave the second command running:

```bash
cd ../../dataprotection-onprem   # from week4; it is next to eva_dec2026
make dev-db
make run
```

**2. Make a token.** Only the owner can do this, in person: the app asks for a new two-step code.

1. Open http://127.0.0.1:8790 and sign in as the owner.
2. Open **Governance → AI programs**. Name the program, for example "Clinic Desk Agent", and its AI provider: the one in the agent's Settings.
3. Choose the tools. There are eight.
4. Include names only if the agent should suggest who owns a task. Staff and vendor names then go to the AI provider.
5. Choose how long it lasts (180 days at most), and confirm that the answers may leave the clinic.
6. Type a **new** code from the authenticator app. The one used to sign in does not work again.

The token is shown once.

**3. Put it into `week4/.env`.** Replace the lines with the same names:

```
CLINIC_MCP_URL=http://127.0.0.1:8790/mcp
CLINIC_MCP_TOKEN=<the token>
```

Then run `chmod 600 .env`. The token is a secret: never put it in a chat, a commit or the video.

**4. Change the panel's Settings.** Set the clinic address to `http://127.0.0.1:8790`, save, and open the panel again. It should say "clinic app over MCP".

**5. Try it.** Ask "What should our clinic do first?", and compare the Clinic tab with the clinic app.

## What could take longer

- **Problems in the test:** the agent's latest changes were tested only against the demo clinic. Allow another 30–60 minutes in case something needs fixing.
- **Missing data:** on 1 January 2027 the development clinic had 9 devices, 15 software installations, 19 vendors, 12 security checklist answers and 70 training records. No backup check was recorded.

## What does not change

- `list_open_deadlines` and the deadline watch still read through the browser tab: stay signed in to the clinic app there.
- Patch tasks stay in `data/patch_register.json`. Tasks made with the demo clinic stay on the dashboard.

## Back to the demo clinic

The [demo video](demo-script.md) uses the real clinic app, so the demo clinic is not needed for it.

1. Run `uv run python -m demo_clinic.server`, and put the two lines it prints into `.env`.
2. Set the address in the panel's Settings to `http://127.0.0.1:8795`, save, and open the panel again.

Keep the real token if you will switch again: the app does not show it twice. Otherwise cancel it under Governance → AI programs and make a new one later.
