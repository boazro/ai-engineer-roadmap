// Values the browser code, the proxy and the agent server must agree on.
export const CHAT_PATH = "/api/chat"; // browser -> our Next.js server
export const AGENT_STREAM_PATH = "/chat/stream"; // our Next.js server -> agent server

export const JSON_CONTENT_TYPE = "application/json";
export const SSE_CONTENT_TYPE = "text/event-stream";

export const SSE_EVENT_SEPARATOR = "\n\n";
export const SSE_DATA_PREFIX = "data: ";
export const SSE_DONE = "[DONE]";

export const AGENT_HOST = process.env.AGENT_HOST ?? "http://localhost"; // compose sets the service name; projects.json gives the port
