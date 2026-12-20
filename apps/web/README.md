# apps/web

One chat UI for all projects. Next.js (App Router), no UI library, no CSS framework.

## Status

| Part | What | Prevents |
|---|---|---|
| 1 ✅ | Chat page + `/api/chat` proxy to one agent server (p06) | Testing every project from curl and the terminal |
| 2 ✅ | `projects.json` + project picker; proxy per project (`/api/chat/[project]`) | One client per project |
| 3 | p11 behind a thin `server.py` | Only p06-p08 being chat-able |
| 4 | Docker + Caddy on Hetzner | Running only on the laptop |

## How it fits

```
browser ──► Next.js  /api/chat/p06 ──► agent server  POST /chat/stream (SSE)
            (adds API_KEY)         (any project with a server.py)
```

The contract a project must follow: `POST /chat/stream` with `{question, thread_id}`, answering SSE events `{thread_id}`, then `{token}`..., then `[DONE]`. Bearer key in the `Authorization` header.

## Run

```bash
cd apps/web
npm install
cp .env.local.example .env.local   # set API_KEY (same key in every project's .env)
npm run dev                        # http://localhost:3000
```

Start an agent server first (see its README), on the port listed in `projects.json`:
p06 `--port 8000`, p07 `--port 8001`, p08 `--port 8002`.

## Add a project

Add `{ id, name, port }` to `projects.json`. The project's server must follow the contract above.

## Files

- `app/chat.tsx`: the chat (state and the streaming loop); puts the components together.
- `app/components/`: small UI pieces, one per file (`Message`, `MessageList`, `ChatForm`, `ProjectPicker`).
- `app/constants.ts`: values shared by browser code, proxy and agent server (paths, SSE format).
- `app/network/`: one file per network call: `sendQuestion.ts` (browser → Next), `forwardToAgentServer.ts` (Next → agent server).
- `app/sse.ts`: `readEvents`, parses the SSE stream (no network).
- `projects.json`: the projects the picker offers and where their servers run.
- `app/api/chat/[project]/route.ts`: the proxy route (looks up the project's URL, calls `forwardToAgentServer`).
