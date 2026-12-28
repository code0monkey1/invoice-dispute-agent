


// ─── How it works (dark band) ────────────────────────────────────────────────

const BAND_STEPS = [
  { title: 'You add the invoice', text: 'Drop in the PDF, or create one here.' },
  { title: 'The agent chases', text: 'Reminders, replies and escalation advice.' },
  { title: 'You approve each email', text: 'Nothing sends from your Gmail without your click.' },
]


export function HowItWorksBand() {
  return (
    <section id="how-it-works" aria-labelledby="how-title" className="on-dark bg-ink text-white scroll-mt-4">
      <div className="max-w-[1180px] mx-auto px-4 sm:px-8 py-12 sm:py-14">
        <h2 id="how-title" className="sr-only">How it works</h2>
        <ol className="grid md:grid-cols-3 gap-8 md:gap-10">
          {BAND_STEPS.map((step, i) => (
            <li key={step.title} className="flex gap-4">
              <span className="w-7 shrink-0 text-[34px] font-bold leading-none">{i + 1}</span>
              <div>
                <h3 className="text-[20px] font-semibold">{step.title}</h3>
                <p className="mt-1 text-[16px] leading-[1.5] text-on-dark">{step.text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
