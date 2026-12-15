import type { components } from "./schema";

export type Health = components["schemas"]["Health"];
export type Regime = components["schemas"]["RegimeOut"];
export type RunCheck = components["schemas"]["RunCheckOut"];
export type PaperStatus = components["schemas"]["PaperStatusOut"];
export type Card = components["schemas"]["CardOut"];
export type EquityPoint = components["schemas"]["EquityPoint"];
export type IndexPoint = components["schemas"]["IndexPoint"];
export type FillRow = components["schemas"]["FillOut"];
export type AlertRow = components["schemas"]["AlertOut"];
export type AiCard = components["schemas"]["AiCardOut"];
export type NewsStatus = components["schemas"]["NewsStatusOut"];
export type AiPickList = components["schemas"]["AiPickListOut"];
export type PickScorecard = components["schemas"]["PickScorecardOut"];
export type AiPlan = components["schemas"]["AiPlanOut"];
export type PlanScorecard = components["schemas"]["PlanScorecardOut"];
export type Peers = components["schemas"]["PeersOut"];
export type PortfolioRisk = components["schemas"]["PortfolioRiskOut"];
export type LaneCompare = components["schemas"]["LaneCompareOut"];
export type TradeBook = components["schemas"]["TradeBookOut"];
export type ClosedTrade = components["schemas"]["ClosedTradeOut"];
export type Holding = components["schemas"]["HoldingOut"];
export type PaperFill = components["schemas"]["PaperFillOut"];

/** Error carrying the HTTP status, so a 404 ("nothing yet") can be shown as an empty state. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

/** The one write action (ADR 0012): start the evening check. */
export async function startRunCheck(): Promise<RunCheck> {
  const response = await fetch("/api/run-check", { method: "POST", headers: { "X-Swing-Edge": "run-check" } });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as RunCheck;
}
