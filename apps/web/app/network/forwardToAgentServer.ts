import { AGENT_STREAM_PATH, JSON_CONTENT_TYPE } from "../constants";

// Our Next.js server -> the agent server. Adds the API key here, so the browser never sees it.
export function forwardToAgentServer(agentUrl: string, body: string) {
  return fetch(`${agentUrl}${AGENT_STREAM_PATH}`, {
    method: "POST",
    headers: {
      "Content-Type": JSON_CONTENT_TYPE,
      Authorization: `Bearer ${process.env.API_KEY}`,
    },
    body,
  });
}
