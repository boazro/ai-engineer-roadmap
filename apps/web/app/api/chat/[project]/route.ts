import projects from "../../../../projects.json";
import { AGENT_HOST, SSE_CONTENT_TYPE } from "../../../constants";
import { forwardToAgentServer } from "../../../network/forwardToAgentServer";

// Proxy: sends the question to the chosen project's server and passes the SSE stream through.
export async function POST(request: Request, { params }: { params: Promise<{ project: string }> }) {
  const { project } = await params;
  const { port } = projects.find((p) => p.id === project)!;
  let upstream: Response;
  try {
    upstream = await forwardToAgentServer(`${AGENT_HOST}:${port}`, await request.text());
  } catch {
    return Response.json(
      { error: `The ${project} server is not running (port ${port}).` },
      { status: 502 },
    );
  }
  if (!upstream.ok) {
    return Response.json({ error: `The ${project} server answered HTTP ${upstream.status}.` }, { status: upstream.status });
  }
  return new Response(upstream.body, { headers: { "Content-Type": SSE_CONTENT_TYPE } });
}
