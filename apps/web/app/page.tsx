import { auth, signIn } from "../auth";
import Chat from "./chat";

export default async function Page() {
  if (await auth()) return <Chat />;
  return (
    <form
      action={async () => {
        "use server";
        await signIn("github");
      }}
    >
      <button>Sign in with GitHub</button>
    </form>
  );
}
