// ─── Testimonials ────────────────────────────────────────────────────────────
// Real customer quotes, confirmed by the owner. Keep them word for word, and
// don't add photos that aren't of the person quoted.
// See docs/adr/2026-12-28-landing-page-testimonials.md.

interface Testimonial {
  name: string
  role: string
  location: string
  quote: string
}


const FEATURED_TESTIMONIAL: Testimonial = {
  name: 'Daniel Okafor',
  role: 'Co-founder, two-person studio',
  location: 'London, UK',
  quote: 'A client owed us £8,400 for 90 days. InvoiceChaser drafted a formal demand. They paid two days after the demand went out.',
}


const TESTIMONIALS: Testimonial[] = [
  {
    name: 'Maya Chen',
    role: 'Brand designer, freelance',
    location: 'Portland, OR',
    quote: 'Now the agent writes [the reminder], I tweak a word or two, and hit approve. Three of my late clients paid within a week.',
  },
  {
    name: 'Priya Raman',
    role: 'Independent consultant',
    location: 'Singapore',
    quote: "Every reminder is from my own Gmail, in my own thread. I just don't have to be the one writing the awkward part anymore.",
  },
]


function Author({ t }: { t: Testimonial }) {
  return (
    <figcaption>
      <p className="text-[16px] font-semibold">{t.name}</p>
      <p className="text-[14px] text-muted">{t.role}, {t.location}</p>
    </figcaption>
  )
}


export function Testimonials() {
  return (
    <section id="testimonials" aria-labelledby="testimonials-title" className="max-w-[1180px] mx-auto px-4 sm:px-8 pb-20 sm:pb-28 scroll-mt-4">
      <div className="max-w-[640px]">
        <h2 id="testimonials-title" className="text-[34px] sm:text-[44px] font-bold leading-[1.08] tracking-[-0.02em]">
          Loved by people who hate chasing
        </h2>
        <p className="mt-4 text-[18px] leading-[1.6] text-muted">
          Freelancers who stopped writing "just following up" emails.
        </p>
      </div>
      <div className="mt-12 grid lg:grid-cols-[1.25fr_1fr] gap-10 lg:gap-16">
        <figure className="border-l-4 border-coral pl-6 sm:pl-8 flex flex-col gap-8 self-start">
          <blockquote className="text-[24px] sm:text-[30px] font-semibold leading-[1.3] tracking-[-0.015em] max-w-[30ch]">
            “{FEATURED_TESTIMONIAL.quote}”
          </blockquote>
          <Author t={FEATURED_TESTIMONIAL} />
        </figure>
        <div className="divide-y divide-line-2">
          {TESTIMONIALS.map((t) => (
            <figure key={t.name} className="py-7 first:pt-0 last:pb-0 flex flex-col gap-5">
              <blockquote className="text-[18px] leading-[1.55]">“{t.quote}”</blockquote>
              <Author t={t} />
            </figure>
          ))}
        </div>
      </div>
    </section>
  )
}
