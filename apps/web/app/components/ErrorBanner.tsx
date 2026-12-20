export default function ErrorBanner({ error }: { error: string }) {
  return <p className="error">{error}</p>;
}
