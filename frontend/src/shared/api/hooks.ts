import { useQuery } from "@tanstack/react-query";
import {
  getJson,
  type AiCard,
  type AiPickList,
  type AiPlan,
  type AlertRow,
  type NewsStatus,
  type PickScorecard,
  type PlanScorecard,
  type Card,
  type EquityPoint,
  type FillRow,
  type Health,
  type IndexPoint,
  type LaneCompare,
  type ChanceBook,
  type LiveBook,
  type LivePrices,
  type LiveStatus,
  type Peers,
  type PortfolioRisk,
  type TradeBook,
  type PaperStatus,
  type Regime,
} from "./client";

export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => getJson<Health>("/health") });
export const useRegime = () => useQuery({ queryKey: ["regime"], queryFn: () => getJson<Regime>("/regime") });
export const usePaperStatus = () =>
  useQuery({ queryKey: ["paper", "status"], queryFn: () => getJson<PaperStatus>("/paper/status") });
export const useBook = (kind: "paper" | "real") =>
  useQuery({ queryKey: [kind, "book"], queryFn: () => getJson<TradeBook>(`/${kind}/book`) });
export const useCard = () => useQuery({ queryKey: ["paper", "card"], queryFn: () => getJson<Card>("/paper/card") });
export const useEquity = () =>
  useQuery({ queryKey: ["paper", "equity"], queryFn: () => getJson<EquityPoint[]>("/paper/equity") });
export const useAlerts = () => useQuery({ queryKey: ["alerts"], queryFn: () => getJson<AlertRow[]>("/alerts") });
export const useAiCard = () => useQuery({ queryKey: ["ai", "card"], queryFn: () => getJson<AiCard>("/ai/card") });
export const useNewsStatus = () =>
  useQuery({ queryKey: ["ai", "news"], queryFn: () => getJson<NewsStatus>("/ai/news/status") });
export const useAiPicks = () => useQuery({ queryKey: ["ai", "picks"], queryFn: () => getJson<AiPickList>("/ai/picks") });
export const usePickScorecard = () =>
  useQuery({ queryKey: ["ai", "scorecard"], queryFn: () => getJson<PickScorecard>("/ai/picks/scorecard") });
export const useAiPlan = () => useQuery({ queryKey: ["ai", "plan"], queryFn: () => getJson<AiPlan>("/ai/plan") });
export const usePlanScorecard = () =>
  useQuery({ queryKey: ["ai", "plan-score"], queryFn: () => getJson<PlanScorecard>("/ai/plan/scorecard") });
export const useAiSwing = () =>
  useQuery({ queryKey: ["ai", "swing"], queryFn: () => getJson<AiPlan>("/ai/swing") });
export const useSwingScorecard = () =>
  useQuery({ queryKey: ["ai", "swing-score"], queryFn: () => getJson<PlanScorecard>("/ai/swing/scorecard") });
const LIVE_REFRESH_MS = 5000;
export const useLiveStatus = () =>
  useQuery({
    queryKey: ["live", "status"],
    queryFn: () => getJson<LiveStatus>("/live/status"),
    refetchInterval: LIVE_REFRESH_MS,
  });
export const useLiveBook = () =>
  useQuery({
    queryKey: ["live", "book"],
    queryFn: () => getJson<LiveBook>("/live/book"),
    refetchInterval: LIVE_REFRESH_MS,
  });
export const useLivePrices = (symbols: string[]) =>
  useQuery({
    queryKey: ["live", "prices", symbols],
    queryFn: () => getJson<LivePrices>(`/live/prices?symbols=${encodeURIComponent(symbols.join(","))}`),
    refetchInterval: LIVE_REFRESH_MS,
    enabled: symbols.length > 0,
  });
export const useChanceBook = () =>
  useQuery({ queryKey: ["v3", "book"], queryFn: () => getJson<ChanceBook>("/v3/book") });
export const usePeers = () => useQuery({ queryKey: ["ai", "peers"], queryFn: () => getJson<Peers>("/ai/peers") });
export const usePortfolioRisk = () =>
  useQuery({ queryKey: ["paper", "risk"], queryFn: () => getJson<PortfolioRisk>("/paper/risk") });
export const useLaneCompare = () =>
  useQuery({ queryKey: ["lanes"], queryFn: () => getJson<LaneCompare>("/lanes/compare") });
export const useFills = () => useQuery({ queryKey: ["fills"], queryFn: () => getJson<FillRow[]>("/journal/fills") });

export function useIndex(name: string, start: string | undefined) {
  return useQuery({
    queryKey: ["index", name, start],
    queryFn: () => getJson<IndexPoint[]>(`/index/${encodeURIComponent(name)}?start=${start}`),
    enabled: Boolean(start),
  });
}
