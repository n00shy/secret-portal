import { useState } from "react";
import { acceptInvite, type User } from "./api";
import { errorText } from "./errors";

export default function Invite({ token, onAccepted }: { token: string; onAccepted: (user: User) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // A click, not a page load, uses up the link: mail scanners open links automatically.
  async function accept() {
    setBusy(true);
    try {
      onAccepted(await acceptInvite(token));
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>You are invited</h2>
      <p>This link works once. Finish setting up your account within one hour.</p>
      <button onClick={accept} disabled={busy}>
        Accept invitation
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
