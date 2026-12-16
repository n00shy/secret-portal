import { useEffect, useState, type FormEvent } from "react";
import { createEmployee, disableUser, listUsers, resendInvite, type Account } from "./api";
import { errorText } from "./errors";

export default function Admin() {
  const [users, setUsers] = useState<Account[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function run(action: () => Promise<unknown>) {
    setError("");
    setNotice("");
    try {
      await action();
      setUsers(await listUsers());
    } catch (e) {
      setError(errorText(e));
    }
  }

  useEffect(() => {
    void run(async () => {});
  }, []);

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const email = String(new FormData(form).get("email"));
    void run(async () => {
      await createEmployee(email);
      setNotice(`Invitation sent to ${email}.`);
      form.reset();
    });
  }

  return (
    <>
      <h2>Employees</h2>
      <form onSubmit={add}>
        <label>
          New employee email
          <input name="email" type="email" required />
        </label>
        <button>Send invitation</button>
      </form>
      {notice && <p>{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ul>
        {users.map((u) => (
          <li key={u.id}>
            {u.email} ({u.role}
            {!u.is_active ? ", disabled" : u.setup_required ? ", setup pending" : ""}){" "}
            {u.is_active && u.setup_required && (
              <button onClick={() => run(() => resendInvite(u.id))}>Resend invitation</button>
            )}{" "}
            {u.role === "employee" && u.is_active && (
              <button onClick={() => confirm(`Disable ${u.email}?`) && run(() => disableUser(u.id))}>Disable</button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
