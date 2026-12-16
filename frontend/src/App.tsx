import { useEffect, useState } from "react";
import Invite from "./Invite";
import { ApiError, getMe, resetPassword, type User } from "./api";
import Forgot from "./Forgot";
import NewPassword from "./NewPassword";
import Home from "./Home";
import Login from "./Login";
import Setup from "./Setup";

export default function App() {
  // undefined = still checking the session, null = signed out.
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [invite, setInvite] = useState(() => new URLSearchParams(location.hash.slice(1)).get("invite"));

  const [reset, setReset] = useState(() => new URLSearchParams(location.hash.slice(1)).get("reset"));
  const [forgot, setForgot] = useState(false);
  const [notice, setNotice] = useState("");

  async function saveReset(password: string) {
    await resetPassword(reset!, password);
    history.replaceState(null, "", location.pathname);
    setReset(null);
    setUser(null);
    setNotice("Password changed. Sign in with the new password.");
  }

  function accepted(invited: User) {
    history.replaceState(null, "", location.pathname);
    setInvite(null);
    setUser(invited);
  }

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
      {reset ? (
        <NewPassword onSave={saveReset} />
      ) : invite ? (
        <Invite token={invite} onAccepted={accepted} />
      ) : user?.setup_required ? (
        <Setup onDone={setUser} />
      ) : user ? (
        <Home user={user} onSignedOut={() => setUser(null)} />
      ) : (
        <>
          {error && <p className="error">{error}</p>}
          {notice && <p>{notice}</p>}
          {forgot ? (
            <Forgot onBack={() => setForgot(false)} />
          ) : (
            <>
              <Login onSignedIn={setUser} />
              <button className="link" onClick={() => setForgot(true)}>
                Forgot password?
              </button>
            </>
          )}
        </>
      )}
    </main>
  );
}
