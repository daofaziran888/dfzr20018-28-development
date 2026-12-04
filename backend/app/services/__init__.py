"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.seed_source import SeedSourceService
from app.services.plot import PlotService
from app.services.cultivation import CultivationService
from app.services.pesticide import PesticideService
from app.services.fertilizer import FertilizerService
from app.services.irrigation import IrrigationService
from app.services.growth import GrowthService
from app.services.harvest import HarvestService
from app.services.processing import ProcessingService
from app.services.quality_test import QualityTestService
from app.services.warehouse import WarehouseService
from app.services.trace_code import TraceCodeService
from app.services.certification import CertificationService
from app.services.purchase import PurchaseService
from app.services.shipment import ShipmentService
from app.services.return_order import ReturnOrderService
from app.services.return_claim import ReturnClaimService
from app.services.price_trend import PriceTrendService
from app.services.annual_output import AnnualOutputService

SERVICES: dict[str, BaseModuleService] = {
    "seed_source": SeedSourceService(),
    "plot": PlotService(),
    "cultivation": CultivationService(),
    "pesticide": PesticideService(),
    "fertilizer": FertilizerService(),
    "irrigation": IrrigationService(),
    "growth": GrowthService(),
    "harvest": HarvestService(),
    "processing": ProcessingService(),
    "quality_test": QualityTestService(),
    "warehouse": WarehouseService(),
    "trace_code": TraceCodeService(),
    "certification": CertificationService(),
    "purchase": PurchaseService(),
    "shipment": ShipmentService(),
    "return_order": ReturnOrderService(),
    "return_claim": ReturnClaimService(),
    "price_trend": PriceTrendService(),
    "annual_output": AnnualOutputService(),
}

# 退件认领单的兼容模块键：同一领域服务、同一份存储（MODULE 固定为 return_claim），
# 便于按 return_claim_order / claim_order / claim 等命名访问同一聚合。
_RETURN_CLAIM_SERVICE = SERVICES["return_claim"]
for _alias in ("return_claim_order", "claim_order", "claim"):
    SERVICES[_alias] = _RETURN_CLAIM_SERVICE


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
