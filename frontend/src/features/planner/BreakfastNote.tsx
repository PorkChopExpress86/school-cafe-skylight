import type { SendResult } from "./types"

/** A small amber note shown beside a publication result only when Breakfast Publication failed. */
export default function BreakfastNote({ result }: { result: SendResult }) {
  if (result.breakfast.ok) return null
  return (
    <span role="note" className="px-2 py-0.5 rounded text-[11px] font-semibold bg-amber-950/80 text-amber-300 border border-amber-800/60">
      {result.breakfast.message}
    </span>
  )
}
