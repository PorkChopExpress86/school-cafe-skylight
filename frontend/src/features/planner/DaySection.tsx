import { MAKE_AT_HOME, type DayMenu, type Kid, type SelectionState } from "./types"
import type { PlannerDayInteraction } from "./usePlannerInteraction"
import SelectionCell from "./SelectionCell"
import PublicationButton from "./PublicationButton"

interface DaySectionProps {
  day: DayMenu
  kids: Kid[]
  selections: Record<number, SelectionState>
  total: number
  sentCount: number
  interaction: PlannerDayInteraction
}

export default function DaySection({
  day,
  kids,
  selections,
  total,
  sentCount,
  interaction,
}: DaySectionProps) {
  const gridCols = { gridTemplateColumns: `1fr repeat(${kids.length}, auto)` }

  const dateObj = new Date(`${day.date}T00:00:00`)
  const dateLabel = dateObj.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  })

  return (
    <section className="bg-slate-900 rounded-xl shadow-lg border border-slate-800 overflow-hidden transition-all hover:border-slate-700">
      <div className="flex flex-wrap items-center justify-between px-5 py-3.5 bg-slate-850 border-b border-slate-800 gap-2">
        <h2 className="font-bold text-white tracking-wide text-base flex items-center gap-2">
          <span className="text-red-500 font-extrabold">{day.weekday}</span>
          <span className="text-slate-400 font-medium text-xs bg-slate-800 px-2 py-0.5 rounded border border-slate-700">
            {dateLabel}
          </span>
        </h2>
        <PublicationButton
          menuDate={day.date}
          total={total}
          sentCount={sentCount}
          result={interaction.result}
          onSend={interaction.onPublication}
          sending={interaction.isPublishing}
        />
      </div>

      {day.breakfast && (
        <div className="px-5 py-2 bg-amber-950/30 border-b border-amber-800/30 flex items-center gap-2 text-xs text-amber-200">
          <span className="font-bold uppercase tracking-wider text-[10px] px-1.5 py-0.5 rounded bg-amber-900/60 text-amber-300 border border-amber-700/50">
            Breakfast Special
          </span>
          <span className="font-medium text-slate-200">{day.breakfast}</span>
        </div>
      )}

      {day.entrees.length === 0 ? (
        <div className="px-4 py-5 sm:px-5 text-slate-500 italic text-sm text-center">No entrees posted for this date.</div>
      ) : (
        <div className="p-3.5 sm:p-5">
          <div
            className="hidden md:grid gap-x-4 items-center pb-2.5 mb-2 border-b border-slate-800 text-xs font-bold text-slate-400 uppercase tracking-wider"
            style={gridCols}
          >
            <div>Entree</div>
            {kids.map((kid) => (
              <div
                key={kid.id}
                className="text-center min-w-20 whitespace-nowrap px-2 py-0.5 rounded font-extrabold text-xs"
                style={{ color: kid.color }}
              >
                {kid.name}
              </div>
            ))}
          </div>

          <div className="space-y-2.5 md:space-y-1">
            {day.entrees.map((item) => (
              <div
                key={item}
                className="flex flex-col gap-2.5 p-3 rounded-xl border border-slate-800/80 bg-slate-900/60 md:bg-transparent md:border-0 md:p-0 md:rounded-lg md:grid md:gap-x-4 md:items-center md:py-2 md:px-2 md:hover:bg-slate-800/60 transition-colors"
                style={gridCols}
              >
                <div className="text-sm font-medium text-slate-200">{item}</div>
                <div className="flex flex-wrap items-center gap-2 md:contents">
                  {kids.map((kid) => {
                    const current = selections[kid.id]
                    const selected = current?.selection === item
                    const publicationState = current?.publication_state ?? "pending"
                    return (
                      <SelectionCell
                        key={kid.id}
                        kid={kid}
                        menuDate={day.date}
                        item={item}
                        selected={selected}
                        isLocked={selected && publicationState !== "pending"}
                        publicationState={publicationState}
                        onSelect={interaction.onSelectionChange}
                      />
                    )
                  })}
                </div>
              </div>
            ))}
          </div>

          <div
            className="flex flex-col gap-2.5 p-3 mt-3 rounded-xl border border-emerald-800/40 bg-emerald-950/20 md:border-0 md:p-0 md:rounded-lg md:grid md:gap-x-4 md:items-center md:py-2 md:px-2 md:mt-3 md:pt-3 md:border-t md:border-slate-800/80"
            style={gridCols}
          >
            <div className="text-sm text-emerald-400 font-semibold flex items-center gap-1.5">
              <span>🏠</span>
              <span>Make at home</span>
            </div>
            <div className="flex flex-wrap items-center gap-2 md:contents">
              {kids.map((kid) => {
                const current = selections[kid.id]
                const selected = current?.selection === MAKE_AT_HOME
                const publicationState = current?.publication_state ?? "pending"
                return (
                  <SelectionCell
                    key={kid.id}
                    kid={kid}
                    menuDate={day.date}
                    item={MAKE_AT_HOME}
                    selected={selected}
                    isLocked={selected && publicationState !== "pending"}
                    publicationState={publicationState}
                    onSelect={interaction.onSelectionChange}
                  />
                )
              })}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
