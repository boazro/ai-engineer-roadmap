export type MessageData = { role: "user" | "agent"; text: string };

export default function Message({ role, text }: MessageData) {
  return <p className={role}>{text}</p>;
}
