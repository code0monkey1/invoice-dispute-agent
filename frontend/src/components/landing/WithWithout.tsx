// ─── With and without ────────────────────────────────────────────────────────

const COMPARISON: [string, string, string][] = [
  ['Writing the email', 'Start from a blank page, every time', 'A draft from your invoice, in the right tone'],
  ['Getting firmer', 'Decide alone how blunt to be', 'The agent suggests the level. You decide.'],
  ['Client replies', 'Search your inbox, update a spreadsheet', 'Saved on the invoice'],
  ['Small claims', 'Research the rules yourself', "Rules for your client's location, plus a filing guide"],
]


export function WithWithout() {
  return (
    <section className="max-w-[1180px] mx-auto px-4 sm:px-8 pb-20 sm:pb-28">
      <h2 className="text-[34px] sm:text-[44px] font-bold leading-[1.08] tracking-[-0.02em] max-w-[18ch]">
        Chasing an invoice, with and without InvoiceChaser
      </h2>
      <div className="mt-10 rounded-xl bg-white border border-line overflow-hidden">
        {/* On phones each row becomes a small grid; explicit roles keep it a table for screen readers. */}
        <table role="table" className="w-full text-left text-[16px]">
          <thead role="rowgroup" className="max-sm:sr-only">
            <tr role="row">
              <th role="columnheader" scope="col" className="px-5 py-3.5 font-medium text-body w-[22%]">Task</th>
              <th role="columnheader" scope="col" className="px-5 py-3.5 font-medium text-body">On your own</th>
              <th role="columnheader" scope="col" className="px-5 py-3.5 font-semibold bg-ink text-white">With InvoiceChaser</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {COMPARISON.map(([task, without, withIt]) => (
              <tr role="row" key={task} className="border-t border-line align-top max-sm:grid max-sm:grid-cols-2 max-sm:first:border-t-0">
                <th role="rowheader" scope="row" className="px-5 pt-4 sm:pb-4 font-semibold max-sm:col-span-2">{task}</th>
                <td role="cell" className="px-5 pt-2 pb-4 sm:pt-4 text-body">
                  <span aria-hidden="true" className="sm:hidden block text-[14px] text-muted">On your own</span>
                  {without}
                </td>
                <td role="cell" className="px-5 pt-2 pb-4 sm:pt-4 bg-card font-medium">
                  <span aria-hidden="true" className="sm:hidden block text-[14px] font-normal text-muted">With InvoiceChaser</span>
                  {withIt}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
