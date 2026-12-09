"use client";

import Link from "next/link";
import { getApp } from "firebase/app";
import { getAuth, signOut } from "firebase/auth";
import { useState } from "react";
import { useFirebaseAuth } from "../providers/firebase-auth";

export function SiteHeader() {
  const { user, loading } = useFirebaseAuth();
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState("");

  async function handleSignOut() {
    setSigningOut(true);
    setError("");
    try {
      await signOut(getAuth(getApp()));
    } catch {
      setError("Could not sign out. Please try again.");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <>
      <header className="topbar">
        <Link aria-label="Social Quiz home" className="brand" href="/">
          <span aria-hidden="true" className="brand-mark">Q</span>
          <span>Social Quiz</span>
        </Link>
        <nav aria-label="Main navigation" className="main-nav">
          <Link href="/#practice">Practice</Link>
          <Link href="/topics">Topics</Link>
          <Link href="/saved">Saved</Link>
          <Link href="/exams">Exams</Link>
          <Link href="/#dashboard">Dashboard</Link>
          {user ? <Link href="/create">Create quiz</Link> : null}
        </nav>
        {loading ? (
          <span className="build-label">LOADING ACCOUNT</span>
        ) : user ? (
          <div className="account-controls">
            <span className="account-name">{user.displayName || user.email || "Learner"}</span>
            <button type="button" disabled={signingOut} onClick={() => void handleSignOut()}>
              {signingOut ? "Signing out..." : "Sign out"}
            </button>
          </div>
        ) : <Link className="build-label" href="/signin">SIGN IN</Link>}
      </header>
      {error ? <p className="auth-error account-error" role="alert">{error}</p> : null}
    </>
  );
}
