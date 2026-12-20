import NextAuth from "next-auth";
import GitHub from "next-auth/providers/github";

// Sign in with GitHub; only users in ALLOWED_USERS get a session.
export const { handlers, auth, signIn } = NextAuth({
  providers: [GitHub],
  callbacks: {
    signIn: ({ profile }) => process.env.ALLOWED_USERS!.split(",").includes(profile!.login as string),
  },
});
