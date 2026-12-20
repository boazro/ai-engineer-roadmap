import { CHAT_PATH, JSON_CONTENT_TYPE } from "../constants";

// Browser -> our Next.js server (the proxy), for one project.
export function sendQuestion(project: string, question: string, threadId?: string) {
  return fetch(`${CHAT_PATH}/${project}`, {
    method: "POST",
    headers: { "Content-Type": JSON_CONTENT_TYPE },
    body: JSON.stringify({ question, thread_id: threadId }),
  });
}
