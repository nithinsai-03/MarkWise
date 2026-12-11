"use client";

import { Barcode, Eye, EyeOff, LogOut } from "lucide-react";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { RequestError, SESSION_EXPIRED, request } from "./reader";
import "./teacher-session.css";

type Teacher = { id: string; email: string };
type SessionState = { status: "checking" | "signed-out" } | { status: "ready"; teacher: Teacher } |
  { status: "error"; message: string };
const TeacherContext = createContext<{ teacher: Teacher; signOut: () => Promise<void>; signingOut: boolean } | null>(null);

function SignIn({ signedIn }: { signedIn: (teacher: Teacher) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const teacher = await request<Teacher>("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      signedIn(teacher);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Sign-in failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <h1 id="teacher-sign-in">Teacher sign in</h1>
    <p>Open your exams and continue grading.</p>
    <form className="teacher-sign-in-form" onSubmit={event => void submit(event)} aria-labelledby="teacher-sign-in">
      <label htmlFor="teacher-email">Email address</label>
      <input id="teacher-email" name="email" type="email" autoComplete="username" autoCapitalize="none"
        value={email} onChange={event => setEmail(event.target.value)} maxLength={254} required disabled={busy} />
      <label htmlFor="teacher-password">Password</label>
      <div className="teacher-password">
        <input id="teacher-password" name="password" type={visible ? "text" : "password"} autoComplete="current-password"
          value={password} onChange={event => setPassword(event.target.value)} maxLength={256} required disabled={busy} />
        <button type="button" className="icon-button" onClick={() => setVisible(value => !value)}
          aria-label={visible ? "Hide password" : "Show password"} disabled={busy}>
          {visible ? <EyeOff size={18} /> : <Eye size={18} />}
        </button>
      </div>
      {error && <p className="teacher-sign-in-error" role="alert">{error}</p>}
      <button type="submit" className="button primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
    </form>
  </>;
}

export function useTeacher() {
  return useContext(TeacherContext);
}

export function SignOutButton() {
  const session = useTeacher();
  if (!session) return null;
  return <button type="button" className="guide-button teacher-sign-out" aria-label="Sign out" disabled={session.signingOut}
    onClick={() => void session.signOut()}>
    <LogOut size={16} /><span>{session.signingOut ? "Signing out…" : "Sign out"}</span>
  </button>;
}

export default function TeacherSession({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionState>({ status: "checking" });
  const [retry, setRetry] = useState(0);
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let controller = new AbortController();
    const check = () => {
      const signal = controller.signal;
      request<Teacher>("/auth/me", { signal }).then(teacher => {
        if (!signal.aborted) setSession({ status: "ready", teacher });
      }).catch((problem: unknown) => {
        if (signal.aborted) return;
        setSession(problem instanceof RequestError && problem.status === 401
          ? { status: "signed-out" }
          : { status: "error", message: problem instanceof Error ? problem.message : "Couldn’t check your sign-in." });
      });
    };
    const expired = () => {
      controller.abort();
      setSession({ status: "signed-out" });
    };
    const restore = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      controller.abort();
      controller = new AbortController();
      setSession({ status: "checking" });
      check();
    };
    check();
    window.addEventListener(SESSION_EXPIRED, expired);
    window.addEventListener("pageshow", restore);
    return () => {
      controller.abort();
      window.removeEventListener(SESSION_EXPIRED, expired);
      window.removeEventListener("pageshow", restore);
    };
  }, [retry]);

  async function signOut() {
    setSigningOut(true);
    setError("");
    try {
      await request("/auth/logout", { method: "POST" });
      setSession({ status: "signed-out" });
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Couldn’t sign out. Try again.");
    } finally {
      setSigningOut(false);
    }
  }

  if (session.status === "ready") return <TeacherContext.Provider value={{ teacher: session.teacher, signOut, signingOut }}>
    {error && <p className="teacher-session-notice" role="alert">{error}</p>}
    {children}
  </TeacherContext.Provider>;

  return <div className="teacher-entry">
    <header className="topbar">
      <div className="brand"><span className="brand-mark"><Barcode aria-hidden="true" /></span>
        <span>Mark<span className="brand-dot">Wise</span></span>
      </div>
    </header>
    <main className="teacher-entry-main">
      <div className="teacher-entry-panel">
        {session.status === "signed-out" && <SignIn signedIn={teacher => setSession({ status: "ready", teacher })} />}
        {session.status === "checking" && <p role="status">Checking your sign-in…</p>}
        {session.status === "error" && <>
          <h1>Teacher sign in</h1>
          <p className="teacher-sign-in-error" role="alert">{session.message}</p>
          <button className="button secondary" onClick={() => {
            setSession({ status: "checking" });
            setRetry(value => value + 1);
          }}>Retry</button>
        </>}
      </div>
    </main>
  </div>;
}
