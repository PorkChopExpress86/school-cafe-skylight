// @vitest-environment jsdom

import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import HistoryPanel from "./HistoryPanel"
import type { HistoryItem } from "./types"

function activity(id: number, created_at: string): HistoryItem {
  return { id, kid_name: "Parker", menu_date: "2026-08-24", selection: "Cheese Pizza", action: "Selected", created_at }
}

describe("HistoryPanel activity times", () => {
  afterEach(cleanup)

  it("shows an offset timestamp in Central Time, whatever zone the browser is in", () => {
    // 02:00 UTC on the 25th is 9 PM on the 24th in Chicago.
    render(<HistoryPanel history={[activity(1, "2026-08-25T02:00:00+00:00"), activity(2, "2026-08-24T21:00:00-05:00")]} />)

    expect(screen.getAllByText("Aug 24, 9:00 PM")).toHaveLength(2)
  })

  it("shows a legacy naive timestamp as the time it was recorded", () => {
    render(<HistoryPanel history={[activity(1, "2026-08-24T10:05:00")]} />)

    expect(screen.getByText("Aug 24, 10:05 AM")).toBeTruthy()
  })

  it("shows a timestamp it cannot read unchanged", () => {
    render(<HistoryPanel history={[activity(1, "yesterday")]} />)

    expect(screen.getByText("yesterday")).toBeTruthy()
  })
})
