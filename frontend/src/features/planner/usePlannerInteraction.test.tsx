// @vitest-environment jsdom

import type { PropsWithChildren } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { select, sendDay, sendWeek } from "./api"
import type { SelectResponse, SendResult, WeekResponse } from "./types"
import { plannerQueryKeys } from "./queryKeys"
import { usePlannerInteraction } from "./usePlannerInteraction"

vi.mock("./api", () => ({
  select: vi.fn(),
  sendDay: vi.fn(),
  sendWeek: vi.fn(),
}))

const MENU_DATE = "2026-08-24"
const DAY_RESULT: SendResult = {
  ok: true,
  message: "Sent 1 to Skylight.",
  sent: 1,
  deleted: 0,
  skipped: 0,
  errors: [],
  results: [],
  breakfast: { ok: true, message: "Breakfast: 1 updated" },
}

const INITIAL_WEEK: WeekResponse = {
  week: [
    {
      date: MENU_DATE,
      weekday: "Monday",
      entrees: ["Cheese Pizza", "Chicken Tenders"],
    },
  ],
  kids: [{ id: 1, name: "Parker", color: "#3B82F6", prefix: "P-" }],
  selections: {
    [MENU_DATE]: {
      1: {
        selection: "Chicken Tenders",
        sent_at: null,
        sent_sitting_id: null,
        publication_state: "pending",
      },
    },
  },
  day_totals: { [MENU_DATE]: 1 },
  day_sent: { [MENU_DATE]: 0 },
  history: [],
  ref: MENU_DATE,
  prev_week: "2026-08-17",
  next_week: "2026-08-31",
  today: MENU_DATE,
  school_cfg: null,
  skylight_cfg: null,
  menu_error: null,
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function renderPlannerInteraction() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Number.POSITIVE_INFINITY },
      mutations: { retry: false, gcTime: Number.POSITIVE_INFINITY },
    },
  })
  queryClient.setQueryData(plannerQueryKeys.week(MENU_DATE), INITIAL_WEEK)
  const invalidate = vi.spyOn(queryClient, "invalidateQueries")
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  return { ...renderHook(() => usePlannerInteraction(), { wrapper }), invalidate, queryClient }
}

describe("Planner Interaction State", () => {
  it("optimistically updates the query cache immediately upon a Selection Change", async () => {
    let resolveSelect: (value: SelectResponse) => void = () => {}
    vi.mocked(select).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSelect = resolve
        }),
    )

    const { result, queryClient } = renderPlannerInteraction()

    act(() => result.current.forDate(MENU_DATE).onSelectionChange(1, MENU_DATE, "Cheese Pizza"))

    await waitFor(() => {
      const cached = queryClient.getQueryData<WeekResponse>(plannerQueryKeys.week(MENU_DATE))
      expect(cached?.selections[MENU_DATE][1]).toEqual({
        selection: "Cheese Pizza",
        sent_at: null,
        sent_sitting_id: null,
        publication_state: "pending",
      })
    })

    // Complete the call
    await act(async () => {
      resolveSelect({
        kid_id: 1,
        menu_date: MENU_DATE,
        selection: "Cheese Pizza",
        sent_at: null,
        day_totals: { [MENU_DATE]: 1 },
        day_sent: { [MENU_DATE]: 0 },
        history: [],
      })
    })
  })

  it("rolls back optimistic selection and surfaces a toast notification upon Selection Change failure", async () => {
    vi.mocked(select).mockRejectedValue(new Error("Network connection lost"))
    const { result, queryClient } = renderPlannerInteraction()

    await act(async () => {
      result.current.forDate(MENU_DATE).onSelectionChange(1, MENU_DATE, "Cheese Pizza")
    })

    await waitFor(() => {
      const cached = queryClient.getQueryData<WeekResponse>(plannerQueryKeys.week(MENU_DATE))
      expect(cached?.selections[MENU_DATE][1].selection).toBe("Chicken Tenders")
    })

    expect(result.current.toast).toEqual({
      message: `Failed to save selection for ${MENU_DATE}. Reverting.`,
    })
  })

  it("reconciles authoritative Planner Readback upon successful Selection Change without refetching", async () => {
    vi.mocked(select).mockResolvedValue({
      kid_id: 1,
      menu_date: MENU_DATE,
      selection: "Cheese Pizza",
      sent_at: null,
      day_totals: { [MENU_DATE]: 1 },
      day_sent: { [MENU_DATE]: 0 },
      history: [
        {
          id: 42,
          kid_name: "Parker",
          menu_date: MENU_DATE,
          selection: "Cheese Pizza",
          action: "Selected",
          created_at: "2026-08-24T10:00:00",
        },
      ],
    })
    const { result, invalidate, queryClient } = renderPlannerInteraction()

    await act(async () => {
      result.current.forDate(MENU_DATE).onSelectionChange(1, MENU_DATE, "Cheese Pizza")
    })

    await waitFor(() => expect(select).toHaveBeenCalledWith(1, MENU_DATE, "Cheese Pizza"))
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: ["week"],
      refetchType: "none",
    })

    const cached = queryClient.getQueryData<WeekResponse>(plannerQueryKeys.week(MENU_DATE))
    expect(cached?.history).toHaveLength(1)
    expect(cached?.history[0].id).toBe(42)
  })

  it("retains a day Publication Outcome and refreshes Planner Readback", async () => {
    vi.mocked(sendDay).mockResolvedValue(DAY_RESULT)
    const { result, invalidate } = renderPlannerInteraction()

    act(() => result.current.forDate(MENU_DATE).onPublication(MENU_DATE))

    await waitFor(() => expect(result.current.forDate(MENU_DATE).result).toEqual(DAY_RESULT))
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["week"] })
  })

  it("retains a week Publication Outcome behind the week interaction", async () => {
    vi.mocked(sendWeek).mockResolvedValue(DAY_RESULT)
    const { result, invalidate } = renderPlannerInteraction()

    act(() => result.current.week.onPublication(MENU_DATE))

    await waitFor(() => expect(result.current.week.result).toEqual(DAY_RESULT))
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["week"] })
  })
})
