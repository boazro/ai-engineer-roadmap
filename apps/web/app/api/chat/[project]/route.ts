import { auth } from "../../../../auth";
import projects from "../../../../projects.json";
import { AGENT_HOST, SSE_CONTENT_TYPE } from "../../../constants";
import { serverDownError, serverHttpError } from "../../../errors";
import { forwardToAgentServer } from "../../../network/forwardToAgentServer";

// Proxy: sends the question to the chosen project's server and passes the SSE stream through.
export async function POST(request: Request, { params }: { params: Promise<{ project: string }> }) {
  // Only signed-in, allowed users can spend the API key.
  if (!(await auth())) return new Response(null, { status: 401 });
  const { project } = await params;
  const { port } = projects.find((p) => p.id === project)!;
  let upstream: Response;
  try {
    upstream = await forwardToAgentServer(`${AGENT_HOST}:${port}`, await request.text());
  } catch {
    return serverDownError(project, port);
  }
  if (!upstream.ok) {
    return serverHttpError(project, upstream.status);
  }
  return new Response(upstream.body, { headers: { "Content-Type": SSE_CONTENT_TYPE } });
}
