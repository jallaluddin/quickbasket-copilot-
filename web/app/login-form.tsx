"use client";

import type { FormEvent } from "react";
import { useState } from "react";

const INVALID_LOGIN_MESSAGE = "Wrong customer ID or digits.";
const EMPTY_FIELDS_MESSAGE =
  "Enter your customer ID and the last 4 digits of your phone number.";
const GENERIC_ERROR_MESSAGE =
  "Unable to log in right now. Please try again.";

type Session = {
  token: string;
  customerId: string;
  name: string;
};

type LoginResponse = {
  token?: unknown;
  customer_id?: unknown;
  name?: unknown;
  detail?: unknown;
};

function readLoginResponse(value: unknown): LoginResponse {
  if (typeof value !== "object" || value === null) {
    return {};
  }
  return value as LoginResponse;
}

export default function LoginForm() {
  const [customerId, setCustomerId] = useState("");
  const [last4, setLast4] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [session, setSession] = useState<Session | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    if (!customerId.trim() || !last4.trim()) {
      setError(EMPTY_FIELDS_MESSAGE);
      return;
    }

    setIsSubmitting(true);
    setError(null);

    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ customer_id: customerId, last4 }),
      });

      const payload = readLoginResponse(
        await response.json().catch(() => ({})),
      );

      if (!response.ok) {
        if (response.status === 401) {
          setError(INVALID_LOGIN_MESSAGE);
        } else {
          setError(
            typeof payload.detail === "string" && payload.detail.trim()
              ? payload.detail
              : GENERIC_ERROR_MESSAGE,
          );
        }
        return;
      }

      if (
        typeof payload.token === "string" &&
        typeof payload.customer_id === "string" &&
        typeof payload.name === "string"
      ) {
        setSession({
          token: payload.token,
          customerId: payload.customer_id,
          name: payload.name,
        });
        setLast4("");
        return;
      }

      setError(GENERIC_ERROR_MESSAGE);
    } catch {
      setError(GENERIC_ERROR_MESSAGE);
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleLogout() {
    const token = session?.token;
    if (!token) {
      setSession(null);
      return;
    }

    try {
      await fetch("/api/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
    } catch {
      // Clear the local session even when the backend cannot be reached.
    } finally {
      setSession(null);
      setCustomerId("");
      setLast4("");
      setError(null);
    }
  }

  if (session) {
    return (
      <section
        aria-labelledby="session-title"
        className="w-full max-w-md rounded-3xl border border-emerald-100 bg-white p-8 shadow-xl shadow-emerald-900/10 sm:p-10"
      >
        <div className="mb-8">
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-emerald-700">
            QuickBasket Support
          </p>
          <h1
            id="session-title"
            className="mt-2 text-3xl font-semibold tracking-tight text-slate-900"
          >
            Welcome, {session.name}
          </h1>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            You are signed in as {session.customerId}.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm leading-6 text-slate-700">
          Your session is active in this browser tab only. Refreshing or
          closing the page signs you out.
        </div>

        <button
          type="button"
          onClick={handleLogout}
          className="mt-6 flex min-h-12 w-full items-center justify-center rounded-xl border border-slate-300 bg-white px-5 py-3 text-base font-semibold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2"
        >
          Log out
        </button>
      </section>
    );
  }

  return (
    <section
      aria-labelledby="login-title"
      className="w-full max-w-md rounded-3xl border border-emerald-100 bg-white p-8 shadow-xl shadow-emerald-900/10 sm:p-10"
    >
      <div className="mb-8">
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-emerald-700">
          QuickBasket Support
        </p>
        <h1
          id="login-title"
          className="mt-2 text-3xl font-semibold tracking-tight text-slate-900"
        >
          Customer sign in
        </h1>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          Use your customer ID and the last 4 digits of the phone number on
          your account.
        </p>
      </div>

      <form onSubmit={handleSubmit} noValidate className="space-y-5">
        <div>
          <label
            htmlFor="customer-id"
            className="block text-sm font-medium text-slate-800"
          >
            Customer ID
          </label>
          <input
            id="customer-id"
            name="customer_id"
            type="text"
            value={customerId}
            onChange={(event) => setCustomerId(event.target.value)}
            placeholder="C-101"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            className="mt-2 block min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/20"
          />
        </div>

        <div>
          <label
            htmlFor="last4"
            className="block text-sm font-medium text-slate-800"
          >
            Last 4 digits of phone
          </label>
          <input
            id="last4"
            name="last4"
            type="text"
            value={last4}
            onChange={(event) => setLast4(event.target.value)}
            placeholder="4567"
            inputMode="numeric"
            autoComplete="off"
            className="mt-2 block min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base tracking-[0.2em] text-slate-900 shadow-sm outline-none transition placeholder:tracking-normal placeholder:text-slate-400 focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/20"
          />
        </div>

        {error ? (
          <p
            role="alert"
            aria-live="assertive"
            className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800"
          >
            {error}
          </p>
        ) : null}

        <button
          type="submit"
          disabled={isSubmitting}
          className="flex min-h-12 w-full items-center justify-center rounded-xl bg-emerald-700 px-5 py-3 text-base font-semibold text-white shadow-sm transition hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isSubmitting ? "Signing in…" : "Log in"}
        </button>
      </form>
    </section>
  );
}
