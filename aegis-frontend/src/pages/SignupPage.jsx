import { Link } from "react-router-dom";

export default function SignupPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto max-w-md px-6 py-20">
        <h2 className="text-2xl font-semibold">Create your Aegis account</h2>
        <form className="mt-6 space-y-4">
          <input className="w-full rounded-md border border-slate-800 bg-slate-900 px-4 py-3" placeholder="Email" />
          <input className="w-full rounded-md border border-slate-800 bg-slate-900 px-4 py-3" placeholder="Password" type="password" />
          <button className="w-full rounded-md bg-emerald-400 py-3 text-sm font-semibold text-slate-950">Create account</button>
        </form>
        <p className="mt-6 text-sm text-slate-400">
          Already have an account? <Link className="text-emerald-300" to="/login">Log in</Link>
        </p>
      </div>
    </div>
  );
}
