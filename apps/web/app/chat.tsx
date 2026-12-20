"use client";

import { useRef, useState } from "react";
import projects from "../projects.json";
import ChatForm from "./components/ChatForm";
import type { MessageData } from "./components/Message";
import MessageList from "./components/MessageList";
import ProjectPicker from "./components/ProjectPicker";
import { sendQuestion } from "./network/sendQuestion";
import { type AgentEvent, readEvents } from "./sse";

export default function Chat() {
  const [messages, setMessages] = useState<MessageData[]>([]);
  const [project, setProject] = useState(projects[0].id);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const threadId = useRef<string>(undefined);

  async function send() {
    const question = input.trim();
    if (!question || loading) return;
    setInput("");
    setLoading(true);

    const history: MessageData[] = [...messages, { role: "user", text: question }];
    let answer = "";
    setMessages([...history, { role: "agent", text: answer }]);

    const response = await sendQuestion(project, question, threadId.current);
    const events: Iterable<AgentEvent> | AsyncIterable<AgentEvent> = response.ok ? readEvents(response.body!) : [{ error: `HTTP ${response.status}` }];
    for await (const event of events) {
      threadId.current = event.thread_id ?? threadId.current;
      answer += event.token ?? event.error ?? "";
      setMessages([...history, { role: "agent", text: answer }]);
    }
    setLoading(false);
  }

  // A new project means a new conversation.
  function changeProject(id: string) {
    setProject(id);
    setMessages([]);
    threadId.current = undefined;
  }

  return (
    <main>
      <ProjectPicker project={project} onChange={changeProject} />
      <MessageList messages={messages} />
      <ChatForm input={input} loading={loading} onInputChange={setInput} onSend={send} />
    </main>
  );
}
