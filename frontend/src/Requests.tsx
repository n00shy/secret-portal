import { useEffect, useState, type FormEvent } from "react";
import {
  createRequest,
  listColleagues,
  listRequests,
  openToken,
  revokeToken,
  sendToken,
  type Colleague,
  type TokenRequest,
} from "./api";
import { errorText } from "./errors";

export default function Requests() {
  const [colleagues, setColleagues] = useState<Colleague[]>([]);
  const [incoming, setIncoming] = useState<TokenRequest[]>([]);
  const [outgoing, setOutgoing] = useState<TokenRequest[]>([]);
  // Held in memory only: gone on refresh or "Hide".
  const [opened, setOpened] = useState<{ id: number; token: string }>();
  const [error, setError] = useState("");

  async function load() {
    const [people, requests] = await Promise.all([listColleagues(), listRequests()]);
    setColleagues(people);
    setIncoming(requests.incoming);
    setOutgoing(requests.outgoing);
  }

  async function run(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
    }
    await load().catch((e) => setError(errorText(e)));
  }

  useEffect(() => {
    void run(async () => {});
  }, []);

  function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    void run(async () => {
      await createRequest(Number(data.get("owner")), String(data.get("reason")));
      form.reset();
    });
  }

  function send(event: FormEvent<HTMLFormElement>, id: number) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("token"));
    void run(() => sendToken(id, token));
  }

  return (
    <>
      <h2>Request a token</h2>
      <form onSubmit={ask}>
        <label>
          From
          <select name="owner" required>
            <option value="">Choose a colleague</option>
            {colleagues.map((c) => (
              <option key={c.id} value={c.id}>
                {c.email}
              </option>
            ))}
          </select>
        </label>
        <label>
          Reason
          <input name="reason" maxLength={200} required />
        </label>
        <button>Request</button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button onClick={() => run(async () => {})}>Refresh</button>

      <h2>Requests to me</h2>
      <ul>
        {incoming.map((r) => (
          <li key={r.id}>
            {r.requester_email}: {r.reason} ({r.status})
            {r.status === "pending" && (
              <form onSubmit={(e) => send(e, r.id)}>
                <label>
                  Token
                  <textarea name="token" maxLength={4096} autoComplete="off" spellCheck={false} required />
                </label>
                <button>Send</button>
              </form>
            )}
            {r.status === "sent" && <button onClick={() => run(() => revokeToken(r.id))}>Delete token</button>}
          </li>
        ))}
      </ul>

      <h2>My requests</h2>
      <ul>
        {outgoing.map((r) => (
          <li key={r.id}>
            {r.owner_email}: {r.reason} ({r.status}){" "}
            {r.status === "sent" && (
              <button onClick={() => run(async () => setOpened({ id: r.id, ...(await openToken(r.id)) }))}>
                Open once
              </button>
            )}
            {opened?.id === r.id && (
              <p>
                <code>{opened.token}</code> <button onClick={() => setOpened(undefined)}>Hide</button>
              </p>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
