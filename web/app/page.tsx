import LoginForm from "./login-form";

export default function Home() {
  return (
    <main className="flex min-h-screen w-full items-center justify-center overflow-x-hidden bg-gradient-to-br from-emerald-50 via-slate-50 to-sky-50 px-4 py-10 sm:px-6">
      <LoginForm />
    </main>
  );
}
