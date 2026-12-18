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
export type ChanceBook = components["schemas"]["ChanceBookOut"];
export type LiveStatus = components["schemas"]["LiveStatusOut"];
export type LiveBook = components["schemas"]["LiveBookOut"];
export type LivePrices = components["schemas"]["LivePricesOut"];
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

/** Start or stop new v3 paper buys (exits always run). Needs the custom header. */
export async function setChanceSwitch(enabled: boolean): Promise<void> {
  const response = await fetch("/api/v3/switch", {
    method: "POST",
    headers: { "X-Swing-Edge": "v3-switch", "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }
}

/** Ask the AI for a swing plan on the latest loaded day (ADR 0014). Needs the custom header. */
export async function askSwing(): Promise<AiPlan> {
  const response = await fetch("/api/ai/swing/ask", { method: "POST", headers: { "X-Swing-Edge": "ai-swing" } });
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return body as AiPlan;
}

async function postMake<T>(path: string): Promise<T> {
  const response = await fetch(path, { method: "POST", headers: { "X-Swing-Edge": "ai-make" } });
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }
  return body as T;
}

/** Ask the AI for the pick list now (ADR 0008), like `swing-edge ai picks --make`. */
export const makePicks = () => postMake<AiPickList>("/api/ai/picks/make");

/** Ask the AI for the full plan now (ADR 0009 C), like `swing-edge ai plan --make`. */
export const makePlan = () => postMake<AiPlan>("/api/ai/plan/make");
