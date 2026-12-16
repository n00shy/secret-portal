import { useState } from "react";
import Admin from "./Admin";
import { ApiError, logout, type User } from "./api";
import Requests from "./Requests";

export default function Home({ user, onSignedOut }: { user: User; onSignedOut: () => void }) {
  const [error, setError] = useState("");

  async function signOut() {
    try {
      await logout();
      onSignedOut();
    } catch (e) {
      // 401 means the session is already gone.
      if (e instanceof ApiError && e.status === 401) onSignedOut();
      else setError("Sign out failed. Try again.");
    }
  }

  return (
    <section>
      <p>Signed in as {user.email}</p>
      <p>Role: {user.role}</p>
      <button onClick={signOut}>Sign out</button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {user.role === "admin" ? <Admin /> : <Requests />}
    </section>
  );
}
