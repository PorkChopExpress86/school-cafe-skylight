import { useCallback, useMemo, useRef, useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { select, sendDay, sendWeek } from "./api"
import { plannerQueryKeys } from "./queryKeys"
import { MAKE_AT_HOME, type SendResult, type WeekResponse } from "./types"

export interface PlannerToast {
  message: string
}

export interface PlannerDayInteraction {
  result: SendResult | null
  isPublishing: boolean
  onSelectionChange: (kidId: number, menuDate: string, selection: string) => void
  onPublication: (menuDate: string) => void
}

export interface PlannerWeekInteraction {
  result: SendResult | null
  isPublishing: boolean
  onPublication: (referenceDate: string) => void
}

export interface PlannerInteractionState {
  week: PlannerWeekInteraction
  forDate: (menuDate: string) => PlannerDayInteraction
  toast: PlannerToast | null
  dismissToast: () => void
}

const isWeekQuery = (query: { queryKey: readonly unknown[] }) =>
  query.queryKey[0] === "week" && query.queryKey[1] !== "month"

function applySelectionToWeek(
  weekData: WeekResponse,
  menuDate: string,
  kidId: number,
  selectionState: WeekResponse["selections"][string][number] | null,
): WeekResponse {
  if (!weekData.week.some((d) => d.date === menuDate)) {
    return weekData
  }
  const currentDay = { ...(weekData.selections[menuDate] ?? {}) }
  if (selectionState) {
    currentDay[kidId] = selectionState
  } else {
    delete currentDay[kidId]
  }

  const nextTotals = {
    ...weekData.day_totals,
    [menuDate]: Object.keys(currentDay).length,
  }
  const nextSent = {
    ...weekData.day_sent,
    [menuDate]: Object.values(currentDay).filter((s) => s.publication_state === "published").length,
  }

  return {
    ...weekData,
    selections: {
      ...weekData.selections,
      [menuDate]: currentDay,
    },
    day_totals: nextTotals,
    day_sent: nextSent,
  }
}

export function usePlannerInteraction(): PlannerInteractionState {
  const queryClient = useQueryClient()
  const [dayPublicationResults, setDayPublicationResults] = useState<Record<string, SendResult>>({})
  const [toast, setToast] = useState<PlannerToast | null>(null)
  const toastTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const showToast = useCallback((message: string) => {
    if (toastTimeoutRef.current) {
      clearTimeout(toastTimeoutRef.current)
    }
    setToast({ message })
    toastTimeoutRef.current = setTimeout(() => {
      setToast(null)
      toastTimeoutRef.current = null
    }, 5000)
  }, [])

  const dismissToast = useCallback(() => {
    if (toastTimeoutRef.current) {
      clearTimeout(toastTimeoutRef.current)
      toastTimeoutRef.current = null
    }
    setToast(null)
  }, [])

  const selectionChange = useMutation({
    mutationFn: ({ kidId, menuDate, selection }: { kidId: number; menuDate: string; selection: string }) =>
      select(kidId, menuDate, selection),
    onMutate: async ({ kidId, menuDate, selection }) => {
      await queryClient.cancelQueries({ predicate: isWeekQuery })

      const previousSelections = new Map<readonly unknown[], WeekResponse["selections"][string][number] | null>()
      const matchingQueries = queryClient.getQueriesData<WeekResponse>({ predicate: isWeekQuery })
      for (const [key, data] of matchingQueries) {
        if (data?.week.some((d) => d.date === menuDate)) {
          previousSelections.set(key, data.selections[menuDate]?.[kidId] ?? null)
        }
      }

      queryClient.setQueriesData<WeekResponse>({ predicate: isWeekQuery }, (old) => {
        if (!old) return old
        return applySelectionToWeek(old, menuDate, kidId, {
          selection,
          sent_at: null,
          sent_sitting_id: null,
          publication_state: "pending",
        })
      })

      return { previousSelections }
    },
    onError: (_err, variables, context) => {
      if (context?.previousSelections) {
        for (const [queryKey, prevSelection] of context.previousSelections) {
          queryClient.setQueryData<WeekResponse>(queryKey, (old) => {
            if (!old) return old
            return applySelectionToWeek(old, variables.menuDate, variables.kidId, prevSelection)
          })
        }
      }
      showToast(`Failed to save selection for ${variables.menuDate}. Reverting.`)
    },
    onSuccess: (result) => {
      const publicationState =
        result.sent_at && result.selection === MAKE_AT_HOME
          ? "make_at_home"
          : result.sent_at
            ? "published"
            : "pending"

      queryClient.setQueriesData<WeekResponse>({ predicate: isWeekQuery }, (old) => {
        if (!old || !old.week.some((d) => d.date === result.menu_date)) return old
        const updated = applySelectionToWeek(old, result.menu_date, result.kid_id, {
          selection: result.selection,
          sent_at: result.sent_at,
          sent_sitting_id: null,
          publication_state: publicationState,
        })
        return {
          ...updated,
          day_totals: {
            ...updated.day_totals,
            ...result.day_totals,
          },
          day_sent: {
            ...updated.day_sent,
            ...result.day_sent,
          },
          history: result.history,
        }
      })
    },
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: plannerQueryKeys.weeks,
        refetchType: "none",
      })
    },
  })
  const dayPublication = useMutation({
    mutationFn: sendDay,
    onSuccess: (result, menuDate) => {
      setDayPublicationResults((previous) => ({ ...previous, [menuDate]: result }))
      void queryClient.invalidateQueries({ queryKey: plannerQueryKeys.weeks })
    },
  })
  const weekPublication = useMutation({
    mutationFn: sendWeek,
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: plannerQueryKeys.weeks }),
  })
  const { mutate: changeSelection } = selectionChange
  const { isPending: isPublishingDay, mutate: publishDay } = dayPublication
  const { data: weekPublicationResult, isPending: isPublishingWeek, mutate: publishWeek } = weekPublication

  return useMemo(() => {
    const dates = new Map<string, PlannerDayInteraction>()
    return {
      week: {
        result: weekPublicationResult ?? null,
        isPublishing: isPublishingWeek,
        onPublication: publishWeek,
      },
      forDate: (menuDate: string) => {
        const existing = dates.get(menuDate)
        if (existing) return existing

        const interaction = {
          result: dayPublicationResults[menuDate] ?? null,
          isPublishing: isPublishingDay,
          onSelectionChange: (kidId: number, selectedDate: string, selection: string) =>
            changeSelection({ kidId, menuDate: selectedDate, selection }),
          onPublication: publishDay,
        }
        dates.set(menuDate, interaction)
        return interaction
      },
      toast,
      dismissToast,
    }
  }, [
    changeSelection,
    dayPublicationResults,
    dismissToast,
    isPublishingDay,
    isPublishingWeek,
    publishDay,
    publishWeek,
    toast,
    weekPublicationResult,
  ])
}
