import { completeSetup, type User } from "./api";
import NewPassword from "./NewPassword";

export default function Setup({ onDone }: { onDone: (user: User) => void }) {
  return <NewPassword onSave={async (password) => onDone(await completeSetup(password))} />;
}
