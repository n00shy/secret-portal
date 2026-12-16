import { useEffect, useState } from "react";
import { ApiError, getMe, type User } from "./api";
import Home from "./Home";
import Login from "./Login";

export default function App() {
  // undefined = still checking the session, null = signed out.
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [error, setError] = useState("");

  useEffect(() => {
    getMe()
      .then(setUser)
      .catch((e) => {
        if (!(e instanceof ApiError && e.status === 401)) setError("Cannot reach the server.");
        setUser(null);
      });
  }, []);

  if (user === undefined) return <main>Loading…</main>;

  return (
    <main>
      <h1>Secret Portal</h1>
      {user ? (
        <Home user={user} onSignedOut={() => setUser(null)} />
      ) : (
        <>
          {error && <p className="error">{error}</p>}
          <Login onSignedIn={setUser} />
        </>
      )}
    </main>
  );
}
