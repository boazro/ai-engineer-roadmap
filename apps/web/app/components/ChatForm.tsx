type Props = {
  input: string;
  loading: boolean;
  onInputChange: (value: string) => void;
  onSend: () => void;
};

export default function ChatForm({ input, loading, onInputChange, onSend }: Props) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSend();
      }}
    >
      <input value={input} onChange={(e) => onInputChange(e.target.value)} placeholder="Ask the agent" />
      <button disabled={loading}>Send</button>
    </form>
  );
}
