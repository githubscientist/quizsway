"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { getApp } from "firebase/app";
import {
  createUserWithEmailAndPassword,
  getAuth,
  GoogleAuthProvider,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
} from "firebase/auth";
import { useFirebaseAuth } from "../providers/firebase-auth";

export default function SignInPage() {
  const router = useRouter();
  const { user } = useFirebaseAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [createMode, setCreateMode] = useState(false);

  async function signInWithGoogle() {
    setBusy(true);
    setError("");
    try {
      await signInWithPopup(getAuth(getApp()), new GoogleAuthProvider());
      router.push("/");
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Google sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const auth = getAuth(getApp());
      if (createMode) {
        await createUserWithEmailAndPassword(auth, email, password);
      } else {
        await signInWithEmailAndPassword(auth, email, password);
      }
      router.push("/");
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setBusy(true);
    setError("");
    try {
      await signOut(getAuth(getApp()));
    } catch {
      setError("Could not sign out. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (user) {
    return (
      <main className="auth-shell">
        <section className="auth-card">
          <p className="eyebrow">YOU&apos;RE SIGNED IN</p>
          <h1>{user.displayName || user.email || "Learner"}</h1>
          {error ? <p className="auth-error" role="alert">{error}</p> : null}
          <button type="button" className="auth-secondary" disabled={busy} onClick={() => void handleSignOut()}>
            {busy ? "Signing out..." : "Sign out"}
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="auth-shell">
      <section className="auth-card">
        <p className="eyebrow">WELCOME TO SOCIAL QUIZ</p>
        <h1>{createMode ? "Create your account." : "Continue learning."}</h1>
        <button type="button" className="auth-google" disabled={busy} onClick={() => void signInWithGoogle()}>
          Continue with Google
        </button>
        <div className="auth-divider"><span>or use email</span></div>
        <form onSubmit={(event) => void submit(event)}>
          <label>
            Email
            <input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <label>
            Password
            <input type="password" autoComplete={createMode ? "new-password" : "current-password"} minLength={6} required value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          {error ? <p className="auth-error" role="alert">{error}</p> : null}
          <button type="submit" className="auth-primary" disabled={busy}>
            {createMode ? "Create account" : "Sign in"}
          </button>
          <button type="button" className="auth-secondary" disabled={busy} onClick={() => setCreateMode((value) => !value)}>
            {createMode ? "Use existing account" : "Create an account"}
          </button>
        </form>
      </section>
    </main>
  );
}
