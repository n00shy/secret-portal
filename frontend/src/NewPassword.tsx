import { useState, type FormEvent } from "react";
import { errorText } from "./errors";

export default function NewPassword({ onSave }: { onSave: (password: string) => Promise<void> }) {
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password"));
    if (password !== form.get("confirm")) {
      setError("Passwords do not match.");
      return;
    }
    setError("");
    try {
      await onSave(password);
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <form onSubmit={submit}>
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
