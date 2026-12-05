import Link from "next/link";

export default function NotFound() {
  return (
    <main id="main" className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="text-lg font-semibold">Page not found</h1>
      <p className="mt-2 text-[13px] text-muted">This page does not exist in BuildSphere.</p>
      <Link href="/" className="mt-4 inline-block text-[13px] text-accent">Go to the dashboard</Link>
    </main>
  );
}
