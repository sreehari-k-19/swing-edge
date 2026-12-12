"""Use case: save the latest FII/DII totals and today's bulk/block deals (daily job)."""

from dataclasses import dataclass

from swing_edge.application.ports.market_data import FlowSource
from swing_edge.application.ports.repositories import FlowRepository


@dataclass(frozen=True, slots=True)
class FlowReport:
    fii_dii: int
    deals: int


def collect_flows(source: FlowSource, repo: FlowRepository) -> FlowReport:
    return FlowReport(repo.upsert_fii_dii(source.fii_dii()), repo.upsert_deals(source.deals()))
