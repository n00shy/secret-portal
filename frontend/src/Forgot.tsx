import { useState, type FormEvent } from "react";
import { forgotPassword } from "./api";
import { errorText } from "./errors";

export default function Forgot({ onBack }: { onBack: () => void }) {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      await forgotPassword(String(new FormData(event.currentTarget).get("email")));
      setSent(true);
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <section>
      <h2>Forgot password</h2>
      {sent ? (
        <p>If this email has an account, a reset link is on its way. It is valid for 30 minutes.</p>
      ) : (
        <form onSubmit={submit}>
          <label>
            Email
            <input name="email" type="email" autoComplete="username" required />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button>Send reset link</button>
        </form>
      )}
      <button className="link" onClick={onBack}>
        Back to sign in
      </button>
    </section>
  );
}
