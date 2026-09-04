import AbsenceMap from "@/components/AbsenceMap";
import NegativeControl from "@/components/NegativeControl";

export default function Home() {
  return (
    <main className="mx-auto max-w-6xl px-6 py-12">
      <header className="mb-10">
        <p className="text-xs font-medium uppercase tracking-widest text-slate-500">
          Blackstart &middot; M0
        </p>
        <h1 className="mt-2 text-4xl font-bold tracking-tight text-slate-900">
          The absence, made visible
        </h1>
        <p className="mt-3 max-w-3xl text-slate-600">
          America&rsquo;s only national outage archive is assembled by scraping
          utilities&rsquo; public outage maps. A utility that publishes nothing
          produces no outages &mdash; so a county with no rows either had power,
          or had nobody watching. These two maps show which counties are seen,
          and who owns their wires.
        </p>
      </header>

      <AbsenceMap />

      <hr className="my-16 border-0 border-t" style={{ borderColor: "#e4e1db" }} />

      <NegativeControl />
    </main>
  );
}
