// All error responses the chat proxy sends, as JSON { error }.

export function serverDownError(project: string, port: number) {
  return Response.json({ error: `The ${project} server is not running (port ${port}).` }, { status: 502 });
}

export function serverHttpError(project: string, status: number) {
  return Response.json({ error: `The ${project} server answered HTTP ${status}.` }, { status });
}
