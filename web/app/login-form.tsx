"use client";

import type { FormEvent } from "react";
import { useRef, useState } from "react";

const INVALID_LOGIN_MESSAGE = "Wrong customer ID or digits.";
const EMPTY_FIELDS_MESSAGE =
  "Enter your customer ID and the last 4 digits of your phone number.";
const GENERIC_ERROR_MESSAGE =
  "Unable to log in right now. Please try again.";
const EMPTY_MESSAGE_ERROR = "Please enter a message.";
const CHAT_ERROR_MESSAGE =
  "Sorry, we could not send your message. Please try again.";
const RATE_LIMIT_MESSAGE =
  "Sorry, you have sent too many messages. Please try again in a few minutes.";
const SESSION_EXPIRED_MESSAGE =
  "Sorry, your session has ended. Please log in again.";
const TICKETS_ERROR_MESSAGE =
  "Sorry, we could not load your tickets. Please try again.";
const HANDOVER_MESSAGE = "I want to talk to a person";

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

type Ticket = {
  ticket_id: string;
  status: string;
};

type PublicTicket = {
  ticket_id: string;
  status: string;
  summary: string;
  order_id: string | null;
  staff_reply: string;
};

type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  text: string;
  sources: string[];
  ticket: Ticket | null;
};

type ChatResponse = {
  reply?: unknown;
  sources?: unknown;
  ticket?: unknown;
};

type TicketsResponse = {
  tickets?: unknown;
};

function readLoginResponse(value: unknown): LoginResponse {
  if (typeof value !== "object" || value === null) {
    return {};
  }
  return value as LoginResponse;
}

function readChatResponse(value: unknown): ChatResponse {
  if (typeof value !== "object" || value === null) {
    return {};
  }
  return value as ChatResponse;
}

function readChatSources(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter(
    (item): item is string =>
      typeof item === "string" && item.trim().length > 0,
  );
}

function readChatTicket(value: unknown): Ticket | null {
  if (typeof value !== "object" || value === null) {
    return null;
  }
  const record = value as Record<string, unknown>;
  if (
    typeof record.ticket_id !== "string" ||
    !record.ticket_id.trim() ||
    typeof record.status !== "string" ||
    !record.status.trim()
  ) {
    return null;
  }
  return {
    ticket_id: record.ticket_id,
    status: record.status,
  };
}

function readTicketsResponse(value: unknown): TicketsResponse {
  if (typeof value !== "object" || value === null) {
    return {};
  }
  return value as TicketsResponse;
}

function readPublicTicket(value: unknown): PublicTicket | null {
  if (typeof value !== "object" || value === null) {
    return null;
  }
  const record = value as Record<string, unknown>;
  if (
    typeof record.ticket_id !== "string" ||
    !record.ticket_id.trim() ||
    typeof record.status !== "string" ||
    !record.status.trim()
  ) {
    return null;
  }
  return {
    ticket_id: record.ticket_id,
    status: record.status,
    summary: typeof record.summary === "string" ? record.summary : "",
    order_id:
      typeof record.order_id === "string" && record.order_id.trim()
        ? record.order_id
        : null,
    staff_reply:
      typeof record.staff_reply === "string" ? record.staff_reply : "",
  };
}

function readPublicTickets(value: unknown): PublicTicket[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const tickets: PublicTicket[] = [];
  for (const item of value) {
    const ticket = readPublicTicket(item);
    if (ticket !== null) {
      tickets.push(ticket);
    }
  }
  return tickets;
}

function normalizeMessage(message: string): string {
  return message.trim();
}

function createChatId(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return `chat-${crypto.randomUUID()}`;
  }
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function TicketPanel({ ticket }: { ticket: Ticket }) {
  return (
    <div className="mt-3 min-w-0 break-words rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2">
      <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
        Support ticket
      </p>
      <p className="mt-1 text-sm text-emerald-900">
        <span className="font-semibold">{ticket.ticket_id}</span>
        <span> · </span>
        <span>{ticket.status}</span>
      </p>
    </div>
  );
}

function TicketsPanel({
  tickets,
  loaded,
  loading,
  error,
}: {
  tickets: PublicTicket[];
  loaded: boolean;
  loading: boolean;
  error: string | null;
}) {
  return (
    <section
      aria-labelledby="tickets-title"
      className="mt-6 w-full min-w-0 rounded-2xl border border-slate-200 bg-slate-50 p-4"
    >
      <h2
        id="tickets-title"
        className="text-lg font-semibold tracking-tight text-slate-900"
      >
        My tickets
      </h2>

      {loading ? (
        <p
          role="status"
          className="mt-4 text-sm leading-6 text-slate-600"
        >
          Loading tickets…
        </p>
      ) : null}

      {error ? (
        <p
          role="alert"
          aria-live="assertive"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800"
        >
          {error}
        </p>
      ) : null}

      {!loading && !error && loaded && tickets.length === 0 ? (
        <p className="mt-4 text-sm leading-6 text-slate-600">
          You have no support tickets yet.
        </p>
      ) : null}

      {tickets.length > 0 ? (
        <ul className="mt-4 space-y-3">
          {tickets.map((ticket) => (
            <li
              key={ticket.ticket_id}
              className="rounded-xl border border-slate-200 bg-white p-4 text-sm leading-6 text-slate-800"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-slate-900">
                  {ticket.ticket_id}
                </p>
                <p className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold uppercase tracking-wide text-emerald-800">
                  {ticket.status}
                </p>
              </div>
              <p className="mt-2 break-words text-slate-800">
                {ticket.summary}
              </p>
              {ticket.order_id ? (
                <p className="mt-1 break-words text-xs text-slate-600">
                  Order: {ticket.order_id}
                </p>
              ) : null}
              <div className="mt-3 border-t border-slate-200 pt-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Staff reply
                </p>
                {ticket.staff_reply ? (
                  <p className="mt-1 break-words whitespace-pre-wrap text-slate-800">
                    {ticket.staff_reply}
                  </p>
                ) : (
                  <p className="mt-1 text-slate-600">No staff reply yet</p>
                )}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function ChatScreen({
  session,
  onLogout,
}: {
  session: Session;
  onLogout: () => Promise<void>;
}) {
  const [chatId, setChatId] = useState<string>(() => createChatId());
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [chatError, setChatError] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [showTickets, setShowTickets] = useState(false);
  const [tickets, setTickets] = useState<PublicTicket[]>([]);
  const [ticketsLoaded, setTicketsLoaded] = useState(false);
  const [isLoadingTickets, setIsLoadingTickets] = useState(false);
  const [ticketsError, setTicketsError] = useState<string | null>(null);
  const nextMessageId = useRef(1);
  const messageInputRef = useRef<HTMLInputElement>(null);

  function handleNewChat() {
    setChatId(createChatId());
    setMessages([]);
    setDraft("");
    setChatError(null);
    setIsSending(false);
    setShowTickets(false);
    setTickets([]);
    setTicketsLoaded(false);
    setIsLoadingTickets(false);
    setTicketsError(null);
    window.setTimeout(() => {
      messageInputRef.current?.focus();
    }, 0);
  }

  async function sendMessage(rawMessage: string) {
    if (isSending) {
      return;
    }

    const trimmedMessage = normalizeMessage(rawMessage);
    if (!trimmedMessage) {
      setChatError(EMPTY_MESSAGE_ERROR);
      return;
    }

    setChatError(null);
    setIsSending(true);

    const userMessage: ChatMessage = {
      id: nextMessageId.current,
      role: "user",
      text: trimmedMessage,
      sources: [],
      ticket: null,
    };
    nextMessageId.current += 1;
    setMessages((current) => [...current, userMessage]);

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${session.token}`,
        },
        body: JSON.stringify({
          chat_id: chatId,
          message: trimmedMessage,
        }),
      });

      const payload = readChatResponse(
        await response.json().catch(() => ({})),
      );

      if (response.status === 401) {
        setChatError(SESSION_EXPIRED_MESSAGE);
        return;
      }
      if (response.status === 429) {
        setChatError(RATE_LIMIT_MESSAGE);
        return;
      }
      if (!response.ok) {
        setChatError(CHAT_ERROR_MESSAGE);
        return;
      }

      const replyText =
        typeof payload.reply === "string" && payload.reply.trim()
          ? payload.reply
          : CHAT_ERROR_MESSAGE;
      const nextSources = readChatSources(payload.sources);
      const assistantMessage: ChatMessage = {
        id: nextMessageId.current,
        role: "assistant",
        text: replyText,
        sources: nextSources,
        ticket: readChatTicket(payload.ticket),
      };
      nextMessageId.current += 1;
      setMessages((current) => [...current, assistantMessage]);
    } catch {
      setChatError(CHAT_ERROR_MESSAGE);
    } finally {
      setIsSending(false);
    }
  }

  async function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSending) {
      return;
    }

    const trimmedMessage = normalizeMessage(draft);
    if (!trimmedMessage) {
      setChatError(EMPTY_MESSAGE_ERROR);
      return;
    }

    setDraft("");
    await sendMessage(trimmedMessage);
  }

  async function loadTickets() {
    if (isLoadingTickets) {
      return;
    }

    setIsLoadingTickets(true);
    setTicketsError(null);
    try {
      const response = await fetch("/api/tickets", {
        method: "GET",
        headers: { Authorization: `Bearer ${session.token}` },
      });
      const payload = readTicketsResponse(
        await response.json().catch(() => ({})),
      );
      if (response.status === 401) {
        setTicketsError(SESSION_EXPIRED_MESSAGE);
        return;
      }
      if (!response.ok) {
        setTicketsError(TICKETS_ERROR_MESSAGE);
        return;
      }
      setTickets(readPublicTickets(payload.tickets));
      setTicketsLoaded(true);
    } catch {
      setTicketsError(TICKETS_ERROR_MESSAGE);
    } finally {
      setIsLoadingTickets(false);
    }
  }

  async function handleShowTickets() {
    setShowTickets(true);
    await loadTickets();
  }

  async function handleTalkToPerson() {
    if (isSending) {
      return;
    }
    setShowTickets(false);
    await sendMessage(HANDOVER_MESSAGE);
  }

  return (
    <section
      aria-labelledby="chat-title"
      className="flex w-full max-w-2xl min-w-0 flex-col rounded-3xl border border-emerald-100 bg-white p-5 shadow-xl shadow-emerald-900/10 sm:p-8"
    >
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-emerald-700">
            QuickBasket Support
          </p>
          <h1
            id="chat-title"
            className="mt-2 text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl"
          >
            Customer support chat
          </h1>
          <p className="mt-1 text-sm leading-6 text-slate-600">
            Signed in as {session.name} ({session.customerId})
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            void onLogout();
          }}
          className="flex min-h-12 items-center justify-center rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2"
        >
          Log out
        </button>
      </header>

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => {
            void handleTalkToPerson();
          }}
          disabled={isSending}
          className="flex min-h-12 items-center justify-center rounded-xl border border-emerald-700 bg-emerald-50 px-4 py-2 text-sm font-semibold text-emerald-900 transition hover:bg-emerald-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          Talk to a person
        </button>
        <button
          type="button"
          onClick={() => {
            if (showTickets) {
              setShowTickets(false);
              return;
            }
            void handleShowTickets();
          }}
          disabled={!showTickets && isLoadingTickets}
          className="flex min-h-12 items-center justify-center rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {showTickets ? "Back to chat" : "My tickets"}
        </button>
        <button
          type="button"
          onClick={handleNewChat}
          className="flex min-h-12 items-center justify-center rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2"
        >
          New chat
        </button>
      </div>

      {showTickets ? (
        <TicketsPanel
          tickets={tickets}
          loaded={ticketsLoaded}
          loading={isLoadingTickets}
          error={ticketsError}
        />
      ) : (
        <>
      <div
        role="log"
        aria-live="polite"
        aria-label="Conversation"
        className="mt-6 flex max-h-[60vh] min-h-64 w-full min-w-0 flex-col gap-3 overflow-x-hidden overflow-y-auto rounded-2xl border border-slate-200 bg-slate-50 p-3 sm:p-4"
      >
        {messages.length === 0 ? (
          <p className="text-sm leading-6 text-slate-600">
            Ask a question about your QuickBasket orders or help topics.
          </p>
        ) : (
          messages.map((message) => (
            <article
              key={message.id}
              className={
                message.role === "user"
                  ? "ml-auto min-w-0 max-w-[85%] rounded-2xl bg-emerald-700 px-4 py-3 text-sm leading-6 text-white"
                  : "mr-auto min-w-0 max-w-[85%] rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm leading-6 text-slate-800"
              }
            >
              <p className="break-words whitespace-pre-wrap">
                {message.text}
              </p>
              {message.sources.length > 0 ? (
                <div className="mt-3 border-t border-slate-200 pt-3">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Sources
                  </p>
                  <ul className="mt-1 space-y-1">
                    {message.sources.map((source) => (
                      <li
                        key={source}
                        className="break-words text-xs leading-5 text-slate-600"
                      >
                        {source}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {message.ticket ? (
                <TicketPanel ticket={message.ticket} />
              ) : null}
            </article>
          ))
        )}
        {isSending ? (
          <p
            role="status"
            className="mr-auto rounded-2xl border border-slate-200 bg-white px-4 py-2 text-sm text-slate-600"
          >
            typing…
          </p>
        ) : null}
      </div>

      {chatError ? (
        <p
          role="alert"
          aria-live="assertive"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800"
        >
          {chatError}
        </p>
      ) : null}

      <form onSubmit={handleSend} noValidate className="mt-4 space-y-3">
        <div>
          <label
            htmlFor="message-input"
            className="block text-sm font-medium text-slate-800"
          >
            Message
          </label>
          <input
            ref={messageInputRef}
            id="message-input"
            name="message"
            type="text"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="Type your message"
            autoComplete="off"
            className="mt-2 block min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/20"
          />
        </div>
        <button
          type="submit"
          disabled={isSending}
          className="flex min-h-12 w-full items-center justify-center rounded-xl bg-emerald-700 px-5 py-3 text-base font-semibold text-white shadow-sm transition hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {isSending ? "Sending…" : "Send"}
        </button>
      </form>
        </>
      )}
    </section>
  );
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
    return <ChatScreen session={session} onLogout={handleLogout} />;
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
