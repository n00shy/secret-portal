import { useState, type FormEvent } from "react";
import { completeSetup, type User } from "./api";
import { errorText } from "./errors";

export default function Setup({ onDone }: { onDone: (user: User) => void }) {
  const [error, setError] = useState("");

  async function finish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password"));
    if (password !== form.get("confirm")) {
      setError("Passwords do not match.");
      return;
    }
    setError("");
    try {
      onDone(await completeSetup(password));
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <form onSubmit={finish}>
      <h2>Set your password</h2>
      <label>
        Password (12+ characters)
        <input name="password" type="password" autoComplete="new-password" minLength={12} maxLength={256} required />
      </label>
      <label>
        Confirm password
        <input name="confirm" type="password" autoComplete="new-password" maxLength={256} required />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button>Save</button>
    </form>
  );
}
