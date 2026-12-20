import Message, { type MessageData } from "./Message";

export default function MessageList({ messages }: { messages: MessageData[] }) {
  return (
    <div className="messages">
      {messages.map((message, i) => (
        <Message key={i} {...message} />
      ))}
    </div>
  );
}
