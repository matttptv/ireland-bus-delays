import { useEffect, useRef, useState, type FormEvent } from "react";
import { call, messageOf, type Key, type NewKey, type RouteName } from "./api";
import { useApi } from "./useApi";

interface Props {
  open: boolean; email: string | null; favourites: RouteName[];
  onClose: () => void; onChange: () => Promise<void>; onChoose: (id: string) => void;
}

export function AccountDialog({ open, email, favourites, onClose, onChange, onChoose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) dialog.current?.showModal(); else dialog.current?.close();
  }, [open]);
  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="account-title" onClick={(event) => event.target === dialog.current && onClose()}>
      {open && (
        <div className="dialog">
          <button className="close" onClick={onClose} aria-label="Close">×</button>
          {email ? <Details email={email} favourites={favourites} onChange={onChange} onChoose={onChoose} /> : <SignIn onChange={onChange} />}
        </div>
      )}
    </dialog>
  );
}

/** Runs one action at a time and shows its error. */
function useAction() {
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const run = async (action: () => Promise<void>) => {
    setBusy(true); setError(null);
    try { await action(); } catch (problem) { setError(messageOf(problem)); } finally { setBusy(false); }
  };
  return { busy, error, run };
}

function SignIn({ onChange }: Pick<Props, "onChange">) {
  const [creating, setCreating] = useState(false), { busy, error, run } = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      await call(creating ? "account" : "session", "POST", { email: form.get("email"), password: form.get("password") });
      await onChange();
    });
  };
  return (
    <form onSubmit={submit}>
      <h2 id="account-title">{creating ? "Create an account" : "Sign in"}</h2>
      <p>Save the routes you take and create keys to use the data in your own project.</p>
      <label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>
      <label>Password<input name="password" type="password" autoComplete={creating ? "new-password" : "current-password"} required minLength={10} maxLength={128} /></label>
      {creating && <p className="hint">At least 10 characters. There is no password recovery yet, so keep it somewhere safe.</p>}
      {error && <p className="problem" role="alert">{error}</p>}
      <button className="main" disabled={busy}>{creating ? "Create account" : "Sign in"}</button>
      <button type="button" className="link" onClick={() => setCreating(!creating)}>{creating ? "I already have an account" : "Create an account"}</button>
    </form>
  );
}

function Details({ email, favourites, onChange, onChoose }: Omit<Props, "open" | "onClose"> & { email: string }) {
  const keys = useApi<Key[]>("keys"), { busy, error, run } = useAction();
  const [made, setMade] = useState<NewKey | null>(null), [leaving, setLeaving] = useState(false);
  const create = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget, name = new FormData(form).get("name");
    void run(async () => { setMade(await call<NewKey>("keys", "POST", { name })); form.reset(); await keys.reload(); });
  };
  const remove = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const password = new FormData(event.currentTarget).get("password");
    void run(async () => { await call("account", "DELETE", { password }); await onChange(); });
  };
  return (
    <>
      <h2 id="account-title">Your account</h2>
      <p>{email}</p>
      {error && <p className="problem" role="alert">{error}</p>}
      <h3>Saved routes</h3>
      {favourites.length ? <div className="saved">{favourites.map((route) => <button key={route.route_id} className="plate" title={route.between ?? ""} onClick={() => onChoose(route.route_id)}>{route.name}</button>)}</div>
        : <p>None yet. Open a route and choose "Save route".</p>}
      <h3>API keys</h3>
      <p>A key allows 300 requests per minute instead of 60. <a href="/docs">Read the API guide</a></p>
      {made && <div className="made" role="status"><p>Copy this key now. It is not shown again.</p><code>{made.key}</code></div>}
      {keys.error && <p className="problem" role="alert">{keys.error}</p>}
      <ul className="keys">{keys.data?.map((key) => (
        <li key={key.key_id}><span>{key.name} <small>ends in {key.hint}</small></span>
          <button className="link" disabled={busy} onClick={() => void run(async () => { await call(`keys/${key.key_id}`, "DELETE"); setMade((old) => (old?.key_id === key.key_id ? null : old)); await keys.reload(); })}>Delete</button></li>))}
      </ul>
      <form className="inline" onSubmit={create}><label>Name of the new key<input name="name" required maxLength={60} placeholder="My laptop" /></label><button className="main" disabled={busy}>Create key</button></form>
      <div className="leave">
        <button className="link" disabled={busy} onClick={() => void run(async () => { await call("session", "DELETE"); await onChange(); })}>Sign out</button>
        <button className="link" onClick={() => setLeaving(!leaving)} aria-expanded={leaving}>Delete account</button>
      </div>
      {leaving && <form className="inline" onSubmit={remove}><label>Your password, to delete the account for good<input name="password" type="password" autoComplete="current-password" required /></label><button className="main danger" disabled={busy}>Delete account</button></form>}
    </>
  );
}
